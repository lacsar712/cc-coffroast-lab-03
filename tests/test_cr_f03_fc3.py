# -*- coding: utf-8 -*-
"""CR-埃塞-05 · fc3（争用失败测）：同一烘焙批两席抢拧一爆目标，不得叠双写。

覆盖两层争用：
1. 炉内批：两席并发拧温，必须双双被炉内闸拒；官方温档始终只有一份、温度不改、
   炉态保持炉内；
2. 炉外可拧批：两席并发合法改温，唯一槽位 + 事务/UPSERT 保证 crack_target
   仍只有一行（后写收敛，不叠双份温档）。
另含 HTTP 并发双请求（经 http_core.handle + 线程屏障）的同一不变量。
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

FRONTEND = str(Path(__file__).resolve().parents[1] / "frontend")


def _setup_batch(tmp_path, monkeypatch, *, batch_no, furnace_state, status, target_c=196.5):
    monkeypatch.setenv("COFFROAST_DATA", str(tmp_path))
    monkeypatch.setenv("LAB_FRONTEND", FRONTEND)
    import db
    db.ensure_db()
    from services import batches_svc as bs

    batch = bs.create_item({
        "batch_no": batch_no, "bean_lot": "BEAN-ETH-05", "charge_kg": 12.0,
        "status": status, "note": "两席争用夹具",
    }, "dispatcher")
    bs.set_furnace_state(batch["id"], furnace_state, "dispatcher", phase="未稳" if furnace_state == "炉内" else "")
    ts = db.now_iso()
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO crack_target(target_no,batch_no,slot,slot_zh,target_c,status,actor,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (f"CTGT-{batch_no}", batch_no, "first_crack", "一爆目标", target_c,
             "正式", "roaster-a", ts, ts))
        conn.execute(
            "INSERT INTO roast_curve(curve_no,batch_no,ramp_c,slot,status,note,actor,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (f"CURV-{batch_no}-CRK", batch_no, target_c, "first_crack_target", "正式",
             "一爆目标温档条", "roaster-a", ts, ts))
        conn.commit()
    return bs, db, batch


def _run_two_seat_race(fn_a, fn_b):
    barrier = threading.Barrier(2)
    out = {"a": [], "b": []}

    def wrap(key, fn):
        barrier.wait(timeout=10)
        try:
            out[key].append(("ok", fn()))
        except Exception as e:  # noqa: BLE001 - 夹具要收集两席结局
            out[key].append(("err", e))

    ta = threading.Thread(target=wrap, args=("a", fn_a))
    tb = threading.Thread(target=wrap, args=("b", fn_b))
    ta.start(); tb.start(); ta.join(15); tb.join(15)
    assert not ta.is_alive() and not tb.is_alive(), "争用线程超时"
    return out


def test_fc3_service_two_seats_race_in_furnace_no_double_profile(tmp_path, monkeypatch):
    bs, db, batch = _setup_batch(
        tmp_path, monkeypatch, batch_no="ETH-RACE-IN", furnace_state="炉内", status="进行中")

    out = _run_two_seat_race(
        lambda: bs.twist_crack_target("ETH-RACE-IN", 200.0, actor="roaster-甲", seat="曲线席·甲"),
        lambda: bs.twist_crack_target("ETH-RACE-IN", 203.5, actor="roaster-乙", seat="曲线席·乙"),
    )
    for key in ("a", "b"):
        assert out[key], f"席次 {key} 未执行"
        kind, payload = out[key][0]
        assert kind == "err", f"炉内抢拧必须被拒，实际结局: {out}"
        assert "炉内" in str(payload)

    targets = bs.list_crack_targets("ETH-RACE-IN")
    assert len(targets) == 1, f"叠了双份温档: {targets}"
    assert float(targets[0]["target_c"]) == 196.5
    with db.connect() as conn:
        n_ct = conn.execute(
            "SELECT COUNT(*) c FROM crack_target WHERE batch_no=? AND slot='first_crack'",
            ("ETH-RACE-IN",)).fetchone()["c"]
        n_cv = conn.execute(
            "SELECT COUNT(*) c FROM roast_curve WHERE batch_no=? AND slot='first_crack_target'",
            ("ETH-RACE-IN",)).fetchone()["c"]
    assert n_ct == 1 and n_cv == 1
    ticket = bs.get_item(batch["id"])
    assert ticket["furnace_state"] == "炉内"
    # 两席拒因都落同一票夹键，票夹仍只有一条当前拒因（后写收敛，不产生温档双写）
    assert ticket.get("last_refusal") and "炉内" in ticket["last_refusal"]


def test_fc3_service_race_twistable_upsert_still_one_row(tmp_path, monkeypatch):
    bs, db, batch = _setup_batch(
        tmp_path, monkeypatch, batch_no="ETH-RACE-OUT", furnace_state="炉外", status="待开")

    out = _run_two_seat_race(
        lambda: bs.twist_crack_target("ETH-RACE-OUT", 198.0, actor="planner-甲", seat="计划席·甲"),
        lambda: bs.twist_crack_target("ETH-RACE-OUT", 199.5, actor="planner-乙", seat="计划席·乙"),
    )
    for key in ("a", "b"):
        kind, payload = out[key][0]
        assert kind == "ok", f"炉外可拧档并发改温应成功，实际: {out}"

    targets = bs.list_crack_targets("ETH-RACE-OUT")
    assert len(targets) == 1, f"唯一槽位被并写出两份: {targets}"
    assert float(targets[0]["target_c"]) in (198.0, 199.5)
    with db.connect() as conn:
        n = conn.execute(
            "SELECT COUNT(*) c FROM crack_target WHERE batch_no=? AND slot='first_crack'",
            ("ETH-RACE-OUT",)).fetchone()["c"]
    assert n == 1


def test_fc3_http_concurrent_two_seat_requests_single_row(tmp_path, monkeypatch):
    bs, db, batch = _setup_batch(
        tmp_path, monkeypatch, batch_no="ETH-RACE-HTTP", furnace_state="炉内", status="进行中")
    from auth import ensure_users
    ensure_users()
    from http_core import handle
    st, body, _ct, _sc, _dc, _redir = handle(
        "POST", "/api/login", {"username": "dispatcher", "password": "coffroast"}, {}, {})
    assert st == 200, body
    token = json.loads(body.decode("utf-8"))["token"]

    barrier = threading.Barrier(2)
    statuses: list[int] = []
    errors: list[str] = []
    lock = threading.Lock()

    def seat(seat_name, temp):
        barrier.wait(timeout=10)
        st, b, _ = handle(
            "POST", "/api/batches/crack-target/twist",
            {"batch_no": "ETH-RACE-HTTP", "target_c": temp, "seat": seat_name},
            {}, {"X-Coffroast-Token": token})[:3]
        with lock:
            statuses.append(st)
            if st != 409:
                errors.append(f"{seat_name} status={st} body={b[:200]!r}")

    t1 = threading.Thread(target=seat, args=("两席抢改·甲", 201.0))
    t2 = threading.Thread(target=seat, args=("两席抢改·乙", 202.0))
    t1.start(); t2.start(); t1.join(15); t2.join(15)
    assert not t1.is_alive() and not t2.is_alive()
    assert errors == [], errors
    assert sorted(statuses) == [409, 409], statuses

    targets = bs.list_crack_targets("ETH-RACE-HTTP")
    assert len(targets) == 1
    assert float(targets[0]["target_c"]) == 196.5
    assert bs.get_item(batch["id"])["furnace_state"] == "炉内"
