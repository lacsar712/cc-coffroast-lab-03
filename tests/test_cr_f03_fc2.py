# -*- coding: utf-8 -*-
"""CR-埃塞-05 · fc2（失败测乙）：一爆齐套灯不得把炉内误涂成可拧绿。

读集合必须拆开「炉内（锁定徽章/红灯）」与「可拧档（绿灯）」：
- policy 纯规则层能判定炉内批次的一爆目标不可拧；
- batches_svc 一爆目标读集合 / 总板按炉态分流；
- roast_gate 齐套灯（snapshot.cr05 / crack_target_gate）对炉内目标给
  locked/red（twistable=False, green=False），对炉外计划批给 twistable/green。
"""
from __future__ import annotations

import json
from pathlib import Path

FRONTEND = str(Path(__file__).resolve().parents[1] / "frontend")


def _seed_two_seats(tmp_path, monkeypatch):
    monkeypatch.setenv("COFFROAST_DATA", str(tmp_path))
    monkeypatch.setenv("LAB_FRONTEND", FRONTEND)
    import db
    db.ensure_db()
    from services import batches_svc as bs

    # 炉内埃塞批：炉火在跑，一爆目标已正式挂档
    bin_ = bs.create_item({
        "batch_no": "ETH-IN-05", "bean_lot": "BEAN-ETH-05", "charge_kg": 12.0,
        "status": "进行中", "note": "埃塞炉内·未稳",
    }, "dispatcher")
    bs.set_furnace_state(bin_["id"], "炉内", "dispatcher", phase="未稳")

    # 炉外计划批：尚未入炉，一爆目标档仍可拧
    bout = bs.create_item({
        "batch_no": "ETH-PLAN-06", "bean_lot": "BEAN-ETH-06", "charge_kg": 10.0,
        "status": "待开", "note": "埃塞备料·待开炉",
    }, "dispatcher")
    bs.set_furnace_state(bout["id"], "炉外", "dispatcher", phase="")

    ts = db.now_iso()
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO crack_target(target_no,batch_no,slot,slot_zh,target_c,status,actor,note,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("CTGT-IN-05", "ETH-IN-05", "first_crack", "一爆目标", 196.5,
             "正式", "roaster-a", "炉内正式目标", ts, ts))
        conn.execute(
            "INSERT INTO crack_target(target_no,batch_no,slot,slot_zh,target_c,status,actor,note,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("CTGT-PLAN-06", "ETH-PLAN-06", "first_crack", "一爆目标", 192.0,
             "草稿", "planner", "开炉前可拧计划档", ts, ts))
        conn.commit()
    return bs, db


def test_fc2_policy_classifies_in_furnace_as_locked(tmp_path, monkeypatch):
    _seed_two_seats(tmp_path, monkeypatch)
    from services import policy

    inside = {"batch_no": "ETH-IN-05", "status": "进行中", "furnace_state": "炉内"}
    outside = {"batch_no": "ETH-PLAN-06", "status": "待开", "furnace_state": "炉外"}

    assert policy.furnace_state_of(inside) == "炉内"
    assert policy.is_in_furnace(inside) is True
    assert policy.can_twist_crack_target(inside) is False

    assert policy.furnace_state_of(outside) == "炉外"
    assert policy.is_in_furnace(outside) is False
    assert policy.can_twist_crack_target(outside) is True

    # 别名键也要认（炉态键压进票夹的不同写法）
    assert policy.is_in_furnace({"furnace": "炉内"}) is True
    assert policy.is_in_furnace({"in_furnace": 1}) is True
    assert policy.is_in_furnace({"status": "炉内"}) is True


def test_fc2_batch_read_set_splits_locked_and_twistable(tmp_path, monkeypatch):
    bs, _db = _seed_two_seats(tmp_path, monkeypatch)

    rd_in = bs.crack_target_read("ETH-IN-05")
    assert rd_in["in_furnace"] is True
    assert rd_in["furnace_state"] == "炉内"
    assert {t["batch_no"] for t in rd_in["split"]["locked"]} == {"ETH-IN-05"}
    assert rd_in["split"]["twistable"] == []
    lamp_in = rd_in["lamp"]
    assert lamp_in["twistable"] is False
    assert lamp_in["green"] is False
    assert lamp_in["tone"] in ("locked", "red")
    assert lamp_in["color"] in ("red", "locked")

    rd_out = bs.crack_target_read("ETH-PLAN-06")
    assert rd_out["in_furnace"] is False
    assert {t["batch_no"] for t in rd_out["split"]["twistable"]} == {"ETH-PLAN-06"}
    assert rd_out["split"]["locked"] == []
    lamp_out = rd_out["lamp"]
    assert lamp_out["twistable"] is True
    assert lamp_out["green"] is True
    assert lamp_out["tone"] == "twistable"
    assert lamp_out["color"] == "green"

    # 总板：炉内与可拧各归其位，炉内绝不出现在可拧集合
    board = bs.crack_target_board()
    in_nos = {t["batch_no"] for t in board["in_furnace"]}
    twist_nos = {t["batch_no"] for t in board["twistable"]}
    assert "ETH-IN-05" in in_nos and "ETH-IN-05" not in twist_nos
    assert "ETH-PLAN-06" in twist_nos and "ETH-PLAN-06" not in in_nos


def test_fc2_roast_gate_completeness_lamp_not_false_green(tmp_path, monkeypatch):
    _seed_two_seats(tmp_path, monkeypatch)
    from services import roast_gate

    gate = roast_gate.crack_target_gate("")
    assert gate["lamp"]["twistable"] is False
    assert gate["lamp"]["green"] is False
    in_locked = gate["split"]["in_furnace"] if gate["split"].get("in_furnace") is not None else gate["split"]["locked"]
    assert any(t["batch_no"] == "ETH-IN-05" for t in in_locked)
    assert all(not t.get("twistable", False) for t in in_locked if t["batch_no"] == "ETH-IN-05")

    snap = roast_gate.snapshot("")
    assert "cr05" in snap
    cr05 = snap["cr05"]
    assert cr05["lamp"]["green"] is False
    # 齐套灯 readiness 条目不得给炉内目标涂绿
    checks = snap["readiness"]["checks"]
    lamp_checks = [c for c in checks if "一爆目标" in str(c.get("title", ""))]
    assert lamp_checks, "readiness 中必须有一爆目标齐套灯条目"
    for c in lamp_checks:
        if c.get("batch_no") == "ETH-IN-05" or c.get("scope") == "in_furnace":
            assert c.get("tone") != "twistable"
            assert c.get("twistable") is False
            assert c.get("color") != "green"

    # 指定炉内引用时，gate 灯直接报锁定
    one = roast_gate.crack_target_gate("ETH-IN-05")
    assert one["in_furnace"] is True
    assert one["lamp"]["tone"] in ("locked", "red")


def test_fc2_http_gate_lamp_payload(tmp_path, monkeypatch):
    _seed_two_seats(tmp_path, monkeypatch)
    from auth import ensure_users
    ensure_users()
    from http_core import handle
    st, body, _ct, _sc, _dc, _redir = handle(
        "POST", "/api/login", {"username": "dispatcher", "password": "coffroast"}, {}, {})
    assert st == 200, body
    token = json.loads(body.decode("utf-8"))["token"]
    headers = {"X-Coffroast-Token": token}

    st, body, _ = handle("GET", "/api/gate/crack-target?ref=ETH-IN-05", None, {}, headers)[:3]
    assert st == 200, body
    data = json.loads(body.decode("utf-8"))
    assert data["in_furnace"] is True
    assert data["lamp"]["green"] is False

    st, body, _ = handle("GET", "/api/batches/crack-targets", None, {}, headers)[:3]
    assert st == 200
    board = json.loads(body.decode("utf-8"))
    # 无 ref 时返回总板分流结构
    assert "split" in board
    assert any(t["batch_no"] == "ETH-IN-05" for t in board["split"].get("locked", []))
