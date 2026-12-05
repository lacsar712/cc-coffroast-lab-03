# -*- coding: utf-8 -*-
"""联读门闩 · 咖啡烘焙曲线台。

CR-埃塞-05：联读快照增挂「一爆目标齐套灯」，读集合按炉态拆开
炉内锁定（红/不可拧）与可拧档（绿），炉内目标绝不被涂成可拧绿。
"""
from __future__ import annotations

from typing import Any

from db import connect


def crack_target_gate(ref: str = "") -> dict[str, Any]:
    """一爆目标齐套灯：委托 batches_svc 的读集合分流，门闩只做联读呈现。"""
    from services import batches_svc
    read = batches_svc.crack_target_read(ref or "")
    lamp = read.get("lamp") or {}
    split = read.get("split") or {}
    return {
        "feature": "CR-埃塞-05",
        "title": "一爆目标齐套灯",
        "ref": ref or "",
        "scope": read.get("scope", "board"),
        "batch_no": read.get("batch_no"),
        "furnace_state": read.get("furnace_state"),
        "in_furnace": bool(read.get("in_furnace")),
        "lamp": lamp,
        "tone": lamp.get("tone"),
        "color": lamp.get("color"),
        "green": bool(lamp.get("green")),
        "twistable": bool(lamp.get("twistable")),
        "twistable_flag": bool(lamp.get("twistable")),
        "label": lamp.get("label", ""),
        "detail": lamp.get("detail", ""),
        "split": split,
        "locked": read.get("locked") or split.get("locked") or [],
        "in_furnace_set": read.get("in_furnace_set") or split.get("in_furnace") or [],
        "twistable_group": read.get("twistable") if isinstance(read.get("twistable"), list) else (
            split.get("twistable") or []),
        "twistable_set": read.get("twistable_set") or split.get("twistable") or [],
        "refusal": read.get("refusal") or read.get("last_refusal"),
    }


# 齐套灯别名。
first_crack_lamp = crack_target_gate
crack_ready_lamp = crack_target_gate


def _cr05_checks(cr05: dict[str, Any]) -> list[dict[str, Any]]:
    """把每份一爆目标温档钉成一条 readiness 灯检：炉内锁定不得显绿。"""
    checks: list[dict[str, Any]] = []
    for t in cr05.get("in_furnace_set", []) or []:
        checks.append({
            "title": f"一爆目标温档·{t.get('batch_no')}",
            "kind": "cr05_crack_target",
            "batch_no": t.get("batch_no"),
            "scope": "in_furnace",
            "ok": False,  # 炉内锁定 = 不可继续拧，通用灯不得走 ok 绿
            "tone": "locked",
            "color": "red",
            "green": False,
            "twistable": False,
            "furnace_state": t.get("furnace_state", "炉内"),
            "target_c": t.get("target_c"),
            "detail": f"炉态={t.get('furnace_state', '炉内')} · 一爆目标 {t.get('target_c')}℃ · 炉内锁定禁拧（红）",
        })
    for t in cr05.get("twistable_set", []) or []:
        checks.append({
            "title": f"一爆目标温档·{t.get('batch_no')}",
            "kind": "cr05_crack_target",
            "batch_no": t.get("batch_no"),
            "scope": "twistable",
            "ok": True,
            "tone": "twistable",
            "color": "green",
            "green": True,
            "twistable": True,
            "furnace_state": t.get("furnace_state", "炉外"),
            "target_c": t.get("target_c"),
            "detail": f"炉态={t.get('furnace_state', '炉外')} · 一爆目标 {t.get('target_c')}℃ · 炉外可拧（绿）",
        })
    return checks


def snapshot(ref: str = "") -> dict[str, Any]:
    with connect() as conn:
        packs = {
        "beans": conn.execute("SELECT * FROM green_bean ORDER BY id DESC LIMIT 8").fetchall(),
        "batches": conn.execute("SELECT * FROM roast_batch ORDER BY id DESC LIMIT 8").fetchall(),
        "curves": conn.execute("SELECT * FROM roast_curve ORDER BY id DESC LIMIT 8").fetchall(),
        "cracks": conn.execute("SELECT * FROM first_crack ORDER BY id DESC LIMIT 8").fetchall(),
        "cools": conn.execute("SELECT * FROM bean_cool ORDER BY id DESC LIMIT 8").fetchall(),
        "cups": conn.execute("SELECT * FROM cup_color ORDER BY id DESC LIMIT 8").fetchall(),
        "moistures": conn.execute("SELECT * FROM moisture_recheck ORDER BY id DESC LIMIT 8").fetchall(),
        "packs": conn.execute("SELECT * FROM pack_seal ORDER BY id DESC LIMIT 8").fetchall(),
        }
    out = {k: [dict(r) for r in rows] for k, rows in packs.items()}
    checks = []
    for k, rows in out.items():
        ok = bool(rows)
        checks.append({
            "title": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })

    # CR-埃塞-05：一爆目标齐套灯（炉内/可拧拆开），挂进联读就绪检查。
    cr05 = crack_target_gate(ref)
    checks.extend(_cr05_checks(cr05))

    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "rules": rules_bundle(),
        "cr05": cr05,
        "readiness": {
            "summary_zh": "联读齐套概览（CR-埃塞-05 起钉死一爆目标炉内闸）",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            if c.get("kind") == "cr05_crack_target":
                items.append({
                    "kind": "炉内禁拧",
                    "ref": c.get("batch_no") or c["title"],
                    "text": c["detail"],
                })
            else:
                items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '咖啡烘焙曲线台', "triage": t, "chain": '生豆入仓 → 烘焙批 → 温升曲线 → 一爆标记 → 出豆冷却 → 色泽杯测 → 含水复测 → 出厂封袋', "rules": rules_bundle()}
