# -*- coding: utf-8 -*-
"""CR-埃塞-05 · fc1（失败测甲）：炉内偷拧一爆目标温。

契约（题面收口）：
- 埃塞批次炉态=炉内（炉火在跑、未稳）时，任何席次拧动一爆目标温档必须被拒；
- 正式一爆目标行（crack_target 唯一槽位 / roast_curve 目标温档条）零改写、行数不增；
- 炉态保持「炉内」，不得被改写；
- 拒因必须压进焙房票夹（roast_batch.last_refusal），烘焙列表 / 详情可读拒因；
- HTTP 写口返回 409 与中文拒因。

本文件是 CR-埃塞-05 的红盘夹具：功能落地前应先见红，禁止无测硬改。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

FRONTEND = str(Path(__file__).resolve().parents[1] / "frontend")


def _seed_eth_in_furnace(tmp_path, monkeypatch, *, furnace_state="炉内", phase="未稳",
                         target_c=196.5, batch_no="ETH-BATC-05"):
    monkeypatch.setenv("COFFROAST_DATA", str(tmp_path))
    monkeypatch.setenv("LAB_FRONTEND", FRONTEND)
    import db
    db.ensure_db()
    from services import batches_svc as bs

    batch = bs.create_item({
        "batch_no": batch_no,
        "bean_lot": "BEAN-ETH-05",
        "charge_kg": 12.0,
        "status": "进行中",
        "note": "埃塞俄比亚·耶加雪菲·炉内曲线席",
    }, "dispatcher")
    bs.set_furnace_state(batch["id"], furnace_state, "dispatcher", phase=phase)

    ts = db.now_iso()
    with db.connect() as conn:
        # 正式一爆目标温档（一爆目标读集合里的唯一官方槽位）
        conn.execute(
            "INSERT INTO crack_target(target_no,batch_no,slot,slot_zh,target_c,seat,status,actor,note,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("CTGT-ETH-05", batch_no, "first_crack", "一爆目标", target_c,
             "曲线席·甲", "正式", "roaster-a", "开炉前拍定的一爆目标温", ts, ts),
        )
        # 温升曲线页上的「温档条」目标行（带槽位标记）
        conn.execute(
            "INSERT INTO roast_curve(curve_no,batch_no,ramp_c,slot,status,note,actor,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            ("CURV-ETH-05-CRK", batch_no, target_c, "first_crack_target", "正式",
             "一爆目标温档条", "roaster-a", ts, ts),
        )
        conn.commit()
    return bs, db, batch, target_c


def _login_token(username="dispatcher", password="coffroast"):
    from auth import ensure_users
    ensure_users()
    from http_core import handle
    st, body, _ct, _sc, _dc, _redir = handle(
        "POST", "/api/login", {"username": username, "password": password}, {}, {})
    assert st == 200, body
    return json.loads(body.decode("utf-8"))["token"]


def test_fc1_service_in_furnace_twist_raises_and_official_row_untouched(tmp_path, monkeypatch):
    bs, db, batch, target_c = _seed_eth_in_furnace(tmp_path, monkeypatch)

    target_before = bs.get_crack_target("ETH-BATC-05")
    assert target_before is not None
    assert float(target_before["target_c"]) == target_c

    with pytest.raises(Exception) as excinfo:
        bs.twist_crack_target("ETH-BATC-05", 201.0, actor="roaster-b", seat="曲线席·乙",
                               note="值班顺手拧高")
    reason = str(excinfo.value)
    assert "炉内" in reason and "一爆目标" in reason, reason

    # 拒因停在烘焙详情条（票夹）
    ticket = bs.get_item(batch["id"])
    assert ticket["furnace_state"] == "炉内"
    assert ticket.get("in_furnace") is True
    refusal = ticket.get("last_refusal") or ""
    assert "炉内" in refusal and "一爆目标" in refusal, refusal
    assert ticket.get("last_refusal_by") == "roaster-b"

    # 一爆目标正式行零改写
    target_after = bs.get_crack_target("ETH-BATC-05")
    assert float(target_after["target_c"]) == target_c
    assert target_after["id"] == target_before["id"]

    # 温档行不增：crack_target 仍只有官方一份
    targets = bs.list_crack_targets("ETH-BATC-05")
    assert len(targets) == 1
    # 温升曲线温档条也不得多出改写行
    with db.connect() as conn:
        curve_rows = conn.execute(
            "SELECT id, ramp_c, slot FROM roast_curve WHERE batch_no=? ORDER BY id",
            ("ETH-BATC-05",)).fetchall()
    assert len(curve_rows) == 1
    assert float(curve_rows[0]["ramp_c"]) == target_c
    assert curve_rows[0]["slot"] == "first_crack_target"

    # 炉态保持炉内（没有被任何写口改掉）
    again = bs.get_item(batch["id"])
    assert again["furnace_state"] == "炉内"
    assert again["status"] == "进行中"


def test_fc1_http_twist_returns_409_and_batch_list_reads_refusal(tmp_path, monkeypatch):
    bs, db, batch, target_c = _seed_eth_in_furnace(tmp_path, monkeypatch)
    token = _login_token()
    from http_core import handle
    headers = {"X-Coffroast-Token": token}

    st, body, _ct, _sc, _dc, _redir = handle(
        "POST", "/api/batches/crack-target/twist",
        {"batch_no": "ETH-BATC-05", "target_c": 202.5, "seat": "曲线席·丙"},
        {}, headers)
    assert st == 409, body
    data = json.loads(body.decode("utf-8"))
    assert data.get("refused") is True
    assert data.get("code") == "CRACK_TARGET_LOCKED_IN_FURNACE"
    assert "炉内" in data["error"] and "一爆目标" in data["error"]

    # 烘焙列表读拒因
    st, body, _ = handle("GET", "/api/batches", None, {}, headers)[:3]
    assert st == 200
    items = json.loads(body.decode("utf-8"))["items"]
    eth = [r for r in items if r["batch_no"] == "ETH-BATC-05"]
    assert len(eth) == 1
    assert eth[0]["furnace_state"] == "炉内"
    assert eth[0].get("last_refusal") and "炉内" in eth[0]["last_refusal"]

    # 详情读集合：炉内档落在 locked/in_furnace，可拧集合为空
    st, body, _ = handle(
        "GET", "/api/batches/crack-targets?batch_no=ETH-BATC-05", None, {}, headers)[:3]
    assert st == 200, body
    read = json.loads(body.decode("utf-8"))
    assert read["in_furnace"] is True
    assert read["split"]["twistable"] == []
    locked = read["split"]["locked"]
    assert len(locked) == 1 and float(locked[0]["target_c"]) == target_c

    # 目标温依旧
    assert float(bs.get_crack_target("ETH-BATC-05")["target_c"]) == target_c


def test_fc1_observer_role_cannot_twist(tmp_path, monkeypatch):
    _seed_eth_in_furnace(tmp_path, monkeypatch)
    token = _login_token("observer", "coffroast")
    from http_core import handle
    st, body, _ = handle(
        "POST", "/api/batches/crack-target/twist",
        {"batch_no": "ETH-BATC-05", "target_c": 200.0}, {},
        {"X-Coffroast-Token": token})[:3]
    assert st == 403
