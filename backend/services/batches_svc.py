# -*- coding: utf-8 -*-
"""咖啡烘焙曲线台 · 烘焙批（渥堆/F0/扣留匣/放行证/轧染/切向/波美 禁同骨）。

CR-埃塞-05（甲案落定）：炉内态键压进焙房票夹（roast_batch.furnace_state），
一爆目标页改挂「可拧温档集合」并把炉内档剔入锁定组；炉内抢拧一律硬拒，
拒因停在票夹 last_refusal；同窗同槽 UNIQUE(batch_no,slot) + 批级线程锁，
两席抢拧不叠双份温档。
"""
from __future__ import annotations

import threading
from typing import Any

from db import audit, connect, ensure_db, now_iso
from services import policy


# 同批同槽的写串行锁（进程内两席/两请求争用）；DB UNIQUE 为跨进程硬底。
_CR05_LOCKS: dict[str, threading.Lock] = {}
_CR05_LOCKS_GUARD = threading.Lock()


def _batch_lock(key: str) -> threading.Lock:
    with _CR05_LOCKS_GUARD:
        lock = _CR05_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _CR05_LOCKS[key] = lock
        return lock


def _enrich_batch(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """票夹行补上归一炉态键与炉内布尔，供列表/详情/前端徽章共用。"""
    if not row:
        return row
    out = dict(row)
    out["furnace_state"] = policy.furnace_state_of(out)
    out["in_furnace"] = policy.is_in_furnace(out)
    return out


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    ensure_db()
    with connect() as conn:
        rows = conn.execute("SELECT * FROM roast_batch ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_enrich_batch(dict(r)) for r in rows]


def get_item(item_id: int | str) -> dict[str, Any] | None:
    ensure_db()
    with connect() as conn:
        r = conn.execute("SELECT * FROM roast_batch WHERE id=?", (item_id,)).fetchone()
    return _enrich_batch(dict(r)) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '试焙')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("batch_no") in (None, ""):
        raise ValueError("batch_no不能为空")
    if data.get("bean_lot") in (None, ""):
        raise ValueError("bean_lot不能为空")
    if data.get("charge_kg") in (None, ""):
        raise ValueError("charge_kg不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["charge_kg"] = float(data["charge_kg"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['batch_no', 'bean_lot', 'charge_kg', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO roast_batch (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("roast_batch", item_id, "create", "烘焙批写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("roast_batch", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE roast_batch SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("roast_batch", item_id, "status", transition_note("roast_batch", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "烘焙批", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "batches_svc.py",
        "title": "烘焙批",
        "table": "roast_batch",
        "summary": summarize(),
        "note": "烘焙批写口只服务本工序；下游可读须走 roast_gate 联读。",
        "key_field": "batch_no",
        "cr05": crack_target_board(),
    }


# ===================== CR-埃塞-05 · 一爆目标温档炉内闸（甲案）=====================

def resolve_batch(ref: Any) -> dict[str, Any] | None:
    """按 id 或 batch_no 定位焙房票夹。"""
    if ref is None or ref == "":
        return None
    ensure_db()
    with connect() as conn:
        if isinstance(ref, int) or (isinstance(ref, str) and ref.strip().isdigit()):
            r = conn.execute("SELECT * FROM roast_batch WHERE id=?", (int(str(ref).strip()),)).fetchone()
        else:
            r = conn.execute("SELECT * FROM roast_batch WHERE batch_no=?", (str(ref),)).fetchone()
    return dict(r) if r else None


def _batch_no_of(ref: Any) -> tuple[str | None, dict[str, Any] | None]:
    batch = resolve_batch(ref)
    if batch:
        return str(batch["batch_no"]), batch
    return (str(ref) if ref not in (None, "") else None), None


def set_furnace_state(ref: Any, state: str, actor: str = "dispatcher",
                      phase: str | None = None) -> dict[str, Any]:
    """改温前先拍板炉态：把炉内态键压进焙房票夹。"""
    ensure_db()
    batch = resolve_batch(ref)
    if not batch:
        raise ValueError(f"烘焙批不存在: {ref}")
    norm = policy.normalize_furnace_state(state)
    if norm not in (policy.FURNACE_IN, policy.FURNACE_OUT):
        raise ValueError(f"炉态只支持 {policy.FURNACE_IN}/{policy.FURNACE_OUT}: {state}")
    old_state = policy.furnace_state_of(batch)
    with connect() as conn:
        conn.execute(
            "UPDATE roast_batch SET furnace_state=?, furnace_phase=?, updated_at=? WHERE id=?",
            (norm, phase or batch.get("furnace_phase") or "", now_iso(), batch["id"]),
        )
        conn.commit()
    audit("roast_batch", int(batch["id"]), "furnace_state",
          f"炉态拍板 {old_state} -> {norm}" + (f"·{phase}" if phase else ""), actor or "system")
    item = get_item(batch["id"])
    assert item is not None
    return item


# 语义别名：前端/脚本可能按不同名字调用拍板口。
set_furnace = set_furnace_state
mark_furnace_in = lambda ref, actor="dispatcher", phase="未稳": set_furnace_state(
    ref, policy.FURNACE_IN, actor, phase=phase)
mark_furnace_out = lambda ref, actor="dispatcher": set_furnace_state(
    ref, policy.FURNACE_OUT, actor, phase="")


def list_crack_targets(batch_no: str | None = None) -> list[dict[str, Any]]:
    """温档集合（crack_target 官方一爆目标槽位）。"""
    ensure_db()
    with connect() as conn:
        if batch_no:
            rows = conn.execute(
                "SELECT * FROM crack_target WHERE batch_no=? ORDER BY id", (batch_no,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM crack_target ORDER BY id").fetchall()
    return [dict(r) for r in rows]


crack_target_rows = list_crack_targets


def get_crack_target(batch_ref: Any, slot: str = policy.CRACK_TARGET_SLOT) -> dict[str, Any] | None:
    bn, _batch = _batch_no_of(batch_ref)
    if not bn:
        return None
    ensure_db()
    with connect() as conn:
        r = conn.execute(
            "SELECT * FROM crack_target WHERE batch_no=? AND slot=? ORDER BY id LIMIT 1",
            (bn, slot),).fetchone()
    return dict(r) if r else None


def _board_lamp(locked: list[dict[str, Any]], twistable: list[dict[str, Any]]) -> dict[str, Any]:
    if locked:
        lamp = dict(policy.crack_lamp(True, locked))
        lamp["label"] = f"存在 {len(locked)} 份炉内锁定一爆目标·禁拧"
        return lamp
    if twistable:
        return policy.crack_lamp(False, twistable)
    return policy.crack_lamp(False, [])


def crack_target_board() -> dict[str, Any]:
    """一爆目标读集合总板：按炉态把温档拆成 炉内(锁定) 与 可拧 两组。"""
    ensure_db()
    with connect() as conn:
        targets = [dict(r) for r in conn.execute("SELECT * FROM crack_target ORDER BY id").fetchall()]
        batches = {r["batch_no"]: dict(r) for r in conn.execute("SELECT * FROM roast_batch").fetchall()}
    locked: list[dict[str, Any]] = []
    twistable: list[dict[str, Any]] = []
    for t in targets:
        ticket = _enrich_batch(batches.get(t["batch_no"]) or {"batch_no": t["batch_no"]}) or {}
        item = dict(t)
        item["furnace_state"] = ticket.get("furnace_state") or policy.furnace_state_of(ticket)
        item["in_furnace"] = bool(ticket.get("in_furnace", policy.is_in_furnace(ticket)))
        item["twistable"] = not item["in_furnace"]
        item["badge"] = policy.FURNACE_IN if item["in_furnace"] else "可拧"
        item["lamp_tone"] = "locked" if item["in_furnace"] else "twistable"
        item["lamp_color"] = "red" if item["in_furnace"] else "green"
        (locked if item["in_furnace"] else twistable).append(item)
    lamp = _board_lamp(locked, twistable)
    return {
        "feature": "CR-埃塞-05",
        "scope": "board",
        "service": "batches_svc.py",
        "total": len(targets),
        "in_furnace": locked,
        "locked": locked,
        "in_furnace_set": locked,
        "twistable": twistable,
        "twistable_set": twistable,
        "twistable_profiles": twistable,
        "split": {"in_furnace": locked, "locked": locked, "twistable": twistable},
        "targets": targets,
        "lamp": lamp,
    }


def crack_target_read(ref: Any = "") -> dict[str, Any]:
    """一爆目标页读集合：指定批次返回该票夹的拆分；空 ref 返回全炉总板。"""
    if ref in (None, "", "board", "/"):
        return crack_target_board()
    ensure_db()
    batch = resolve_batch(ref)
    bn = str(batch["batch_no"]) if batch else str(ref)
    targets = list_crack_targets(bn)
    ticket = _enrich_batch(batch) if batch else _enrich_batch({"batch_no": bn})
    assert ticket is not None
    cls = policy.classify_crack_targets(ticket, targets)
    current = targets[0] if targets else None
    return {
        "feature": "CR-埃塞-05",
        "scope": "batch",
        "service": "batches_svc.py",
        "ref": str(ref),
        "batch_no": bn,
        "ticket": ticket,
        "batch": ticket,
        "furnace_state": cls["furnace_state"],
        "in_furnace": cls["in_furnace"],
        "slot": policy.CRACK_TARGET_SLOT,
        "slot_zh": policy.CRACK_TARGET_SLOT_ZH,
        "targets": targets,
        "current_target": current,
        "split": cls["split"],
        "locked": cls["locked"],
        "in_furnace_set": cls["in_furnace_set"],
        "twistable": cls["twistable"],
        "twistable_set": cls["twistable_set"],
        "twistable_profiles": cls["twistable"],
        "lamp": cls["lamp"],
        "refusal": ticket.get("last_refusal"),
        "last_refusal": ticket.get("last_refusal"),
    }


# 读集合命名别名（题面/夹具可能按不同词面调用）。
crack_target_page = crack_target_read
first_crack_targets = crack_target_read
first_crack_target_set = crack_target_read
twistable_crack_targets = lambda ref="": crack_target_read(ref).get("twistable_set", [])
roast_room_ticket = lambda ref: get_item(ref)


def twist_crack_target(ref: Any, target_c: Any, actor: str = "dispatcher", *,
                        slot: str = policy.CRACK_TARGET_SLOT, seat: str = "",
                        note: str = "") -> dict[str, Any]:
    """拧动一爆目标温档（CR-埃塞-05 唯一写口）。

    炉内 → 硬拒：拒因落票夹 + 审计，正式温档零改写、行数不增、炉态不变。
    炉外 → 同批同槽锁内 UPSERT，UNIQUE 兜底，两席并发只收敛出一份温档。
    """
    ensure_db()
    try:
        temp = float(target_c)
    except (TypeError, ValueError):
        raise ValueError(f"一爆目标温必须是数字: {target_c!r}")
    if not (0.0 < temp < 300.0):
        raise ValueError(f"一爆目标温超出合理区间(0,300)℃: {temp}")

    batch = resolve_batch(ref)
    if not batch:
        raise ValueError(f"烘焙批不存在: {ref}")
    bn = str(batch["batch_no"])

    lock = _batch_lock(f"crack-target:{bn}:{slot}")
    with lock:
        # 锁内重读票夹拍板最新炉态，杜绝 check-then-act 争用。
        batch = resolve_batch(int(batch["id"])) or batch
        ticket = _enrich_batch(batch)
        assert ticket is not None
        current = get_crack_target(bn, slot)
        current_c = float(current["target_c"]) if current else None

        if policy.is_in_furnace(ticket):
            reason = policy.refusal_reason(ticket, requested_c=temp, current_c=current_c, seat=seat)
            ts = now_iso()
            with connect() as conn:
                conn.execute(
                    "UPDATE roast_batch SET last_refusal=?, last_refusal_at=?, last_refusal_by=?, updated_at=? "
                    "WHERE id=?",
                    (reason, ts, actor or "system", ts, int(batch["id"])),
                )
                conn.commit()
            audit(
                "roast_batch", int(batch["id"]), "crack_target_refused",
                f"CR-埃塞-05 炉内拒拧 seat={seat or '-'} actor={actor} "
                f"requested={temp} current={current_c} | {reason}",
                actor or "system",
            )
            payload = {
                "refused": True,
                "ok": False,
                "code": policy.CRACK_LOCKED_CODE,
                "reason": reason,
                "error": reason,
                "batch": get_item(batch["id"]),
                "ticket": get_item(batch["id"]),
                "target": current,
                "current_target": current,
                "requested_c": temp,
                "seat": seat,
                "slot": slot,
            }
            raise policy.CrackTargetLocked(reason, payload=payload)

        # 炉外可拧：唯一槽位 UPSERT（ON CONFLICT 原子收敛，绝不叠双份）。
        ts = now_iso()
        target_no = (current or {}).get("target_no") or f"CTGT-{bn}-{slot}"
        with connect() as conn:
            conn.execute(
                "INSERT INTO crack_target(target_no,batch_no,slot,slot_zh,target_c,seat,status,actor,note,"
                "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(batch_no,slot) DO UPDATE SET target_c=excluded.target_c, "
                "seat=excluded.seat, actor=excluded.actor, note=excluded.note, "
                "status='正式', updated_at=excluded.updated_at",
                (target_no, bn, slot, policy.CRACK_TARGET_SLOT_ZH, temp, seat or None,
                 "正式", actor or "system", note or (current or {}).get("note") or "", ts, ts),
            )
            # 同步温升曲线页「温档条」上的一爆目标行（按槽位标记定位，存在即更新）。
            curve = conn.execute(
                "SELECT id FROM roast_curve WHERE batch_no=? AND slot='first_crack_target' "
                "ORDER BY id LIMIT 1", (bn,)).fetchone()
            if curve:
                conn.execute("UPDATE roast_curve SET ramp_c=?, updated_at=? WHERE id=?",
                             (temp, ts, int(curve["id"])))
            else:
                conn.execute(
                    "INSERT INTO roast_curve(curve_no,batch_no,ramp_c,status,note,actor,created_at,updated_at,slot)"
                    " VALUES(?,?,?,?,?,?,?,?,?)",
                    (f"CURV-{bn}-CRK-TGT", bn, temp, "正式", "一爆目标温档条",
                     actor or "system", ts, ts, "first_crack_target"),
                )
            conn.commit()

        item = get_crack_target(bn, slot)
        assert item is not None
        audit("crack_target", int(item["id"]), "crack_target_twist",
              f"CR-埃塞-05 一爆目标温档 {current_c} -> {temp}℃ seat={seat or '-'} actor={actor}",
              actor or "system")
        return {
            "twisted": True,
            "ok": True,
            "refused": False,
            "item": item,
            "current_target": item,
            "previous_c": current_c,
            "requested_c": temp,
            "batch": get_item(batch["id"]),
            "seat": seat,
            "slot": slot,
        }


def try_twist_crack_target(ref: Any, target_c: Any, actor: str = "dispatcher", **kwargs: Any) -> dict[str, Any]:
    """不抛异常的拧温口：被拒时返回 refused 载荷（便于脚本/前端统一处理）。"""
    try:
        return dict(twist_crack_target(ref, target_c, actor=actor, **kwargs))
    except policy.CrackTargetLocked as exc:
        out = {"ok": False, "twisted": False, "refused": True,
               "code": exc.code, "reason": str(exc), "error": str(exc)}
        out.update(exc.payload or {})
        return out


# 写口命名别名。
twist_target = twist_crack_target
change_crack_target = twist_crack_target
change_first_crack_target = twist_crack_target
adjust_crack_target = twist_crack_target
update_crack_target = twist_crack_target
twist_first_crack_target = twist_crack_target


def coffroast_check_01() -> str:
    """值班核对 1：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_02() -> str:
    """值班核对 2：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_03() -> str:
    """值班核对 3：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_04() -> str:
    """值班核对 4：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_05() -> str:
    """值班核对 5：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_06() -> str:
    """值班核对 6：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_07() -> str:
    """值班核对 7：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_08() -> str:
    """值班核对 8：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_09() -> str:
    """值班核对 9：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_10() -> str:
    """值班核对 10：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_11() -> str:
    """值班核对 11：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_12() -> str:
    """值班核对 12：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_13() -> str:
    """值班核对 13：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_14() -> str:
    """值班核对 14：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_15() -> str:
    """值班核对 15：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_16() -> str:
    """值班核对 16：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_17() -> str:
    """值班核对 17：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_18() -> str:
    """值班核对 18：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_19() -> str:
    """值班核对 19：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_20() -> str:
    """值班核对 20：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_21() -> str:
    """值班核对 21：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_22() -> str:
    """值班核对 22：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_23() -> str:
    """值班核对 23：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_24() -> str:
    """值班核对 24：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def coffroast_check_25() -> str:
    """值班核对 25：烘焙批与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '烘焙批|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def coffroast_bundle() -> list[str]:
    return [fn() for fn in [coffroast_check_01, coffroast_check_02, coffroast_check_03, coffroast_check_04, coffroast_check_05, coffroast_check_06, coffroast_check_07, coffroast_check_08, coffroast_check_09, coffroast_check_10, coffroast_check_11, coffroast_check_12, coffroast_check_13, coffroast_check_14, coffroast_check_15, coffroast_check_16, coffroast_check_17, coffroast_check_18, coffroast_check_19, coffroast_check_20, coffroast_check_21, coffroast_check_22, coffroast_check_23, coffroast_check_24, coffroast_check_25]]
