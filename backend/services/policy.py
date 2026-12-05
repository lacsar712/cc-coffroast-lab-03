# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import Any

ALLOWED = {
    'green_bean': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'roast_batch': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'roast_curve': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'first_crack': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'bean_cool': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'cup_color': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'moisture_recheck': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
    'pack_seal': ['失败', '已完成', '已封', '已签发', '待上架', '待入', '待压', '待开', '待成', '待捻', '待校', '待测', '待记', '待走', '未判', '未检', '未测', '未清', '未满', '未稳', '未记', '未评', '未齐', '正式', '草稿', '试凝', '试拆', '试焙', '试煮', '试配', '进行中', '降温中'],
}

# CR-埃塞-05：炉态是独立「炉内态键」，同时补进状态白名单以备 status 落键。
for _table in ALLOWED:
    for _token in ("炉内", "炉外"):
        if _token not in ALLOWED[_table]:
            ALLOWED[_table].append(_token)


def validate_status(table: str, status: str) -> None:
    allowed = ALLOWED.get(table)
    if allowed is None:
        return
    if status not in allowed:
        raise ValueError(f"状态不允许: {status}")


def transition_note(table: str, old: str, new: str) -> str:
    return f"{table} {old} -> {new}"


def policy_bundle() -> dict:
    return {
        "product": 'cc-coffroast-lab',
        "title": '咖啡烘焙曲线台',
        "chain": '生豆入仓 → 烘焙批 → 温升曲线 → 一爆标记 → 出豆冷却 → 色泽杯测 → 含水复测 → 出厂封袋',
        "forbid": '渥堆/F0/扣留匣/放行证/轧染/切向/波美',
        "tables": list(ALLOWED.keys()),
        "cr05": cr05_policy(),
    }


# ===================== CR-埃塞-05 · 炉内一爆目标温档闸 =====================
# 本闸只收一件事：埃塞批次炉内（炉火在跑）时，禁止拧动一爆目标温档。
# 炉外 / 计划档仍然可拧；不扩大到其他工序或其他温档。

FURNACE_IN = "炉内"
FURNACE_OUT = "炉外"
CRACK_TARGET_SLOT = "first_crack"
CRACK_TARGET_SLOT_ZH = "一爆目标"
CRACK_LOCKED_CODE = "CRACK_TARGET_LOCKED_IN_FURNACE"

_FURNACE_IN_TOKENS = {
    "炉内", "在炉", "炉中", "入炉", "炉里", "in", "inside", "running",
    "roasting", "active", "1", "true", "yes",
}
_FURNACE_OUT_TOKENS = {
    "炉外", "出炉", "出炉", "不在炉", "炉后", "out", "outside", "done",
    "0", "false", "no",
}
# 未显式炉态键时，status 的兜底判定（进行中=炉火在跑）。
_IN_FURNACE_STATUS = {"炉内", "进行中"}
_OUT_FURNACE_STATUS = {
    "待开", "草稿", "试焙", "试煮", "试凝", "试拆", "试配", "已完成",
    "已封", "已签发", "失败", "降温中",
}
_FURNACE_KEYS = (
    "furnace_state", "furnace", "furnace_status", "furnaceState",
    "炉态", "炉内态", "in_furnace", "is_in_furnace",
)


class CrackTargetLocked(ValueError):
    """炉内批次拧动一爆目标温档 —— 闸口拒绝。"""

    code = CRACK_LOCKED_CODE

    def __init__(self, reason: str, *, code: str | None = None, payload: dict | None = None):
        super().__init__(reason)
        if code:
            self.code = code
        self.payload = payload or {}


# 语义别名，方便不同调用面引用。
GateDeniedError = CrackTargetLocked
Cr05GateDenied = CrackTargetLocked


def normalize_furnace_state(value: Any) -> str | None:
    """把各种炉态键写法归一为 '炉内' / '炉外'；无法识别返回去空白原值。"""
    if value is None:
        return None
    if isinstance(value, bool):
        return FURNACE_IN if value else FURNACE_OUT
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return FURNACE_IN if int(value) == 1 else FURNACE_OUT
    text = str(value).strip()
    if not text:
        return None
    low = text.lower()
    if low in _FURNACE_IN_TOKENS or any(tok in text for tok in ("炉内", "在炉", "炉中", "入炉")):
        return FURNACE_IN
    if low in _FURNACE_OUT_TOKENS or any(tok in text for tok in ("炉外", "出炉", "出炉")):
        return FURNACE_OUT
    return text


def furnace_state_of(batch: dict | None) -> str:
    """改温前先拍板炉态：优先焙房票夹上的炉态键，再退回 status 兜底。"""
    if not isinstance(batch, dict):
        return FURNACE_OUT
    for key in _FURNACE_KEYS:
        if key in batch and batch[key] is not None and str(batch[key]).strip() != "":
            norm = normalize_furnace_state(batch[key])
            if norm in (FURNACE_IN, FURNACE_OUT):
                return norm
    status = str(batch.get("status") or "").strip()
    if status in _IN_FURNACE_STATUS:
        return FURNACE_IN
    if status in _OUT_FURNACE_STATUS:
        return FURNACE_OUT
    # 未拍板的陌生态：保守视为炉外（闸只拦明确炉内，避免误伤计划档）。
    return FURNACE_OUT


def is_in_furnace(batch: dict | None) -> bool:
    return furnace_state_of(batch) == FURNACE_IN


def can_twist_crack_target(batch: dict | None) -> bool:
    """埃塞一爆席只拦炉内拧温档；炉外可拧。"""
    return not is_in_furnace(batch)


def crack_lamp(in_furnace: bool, targets: list[dict] | None = None) -> dict[str, Any]:
    """一爆齐套灯：炉内=锁定红（绝不可涂成可拧绿）；炉外=可拧绿；无档=灰。"""
    targets = targets or []
    if not targets:
        return {
            "key": "crack_target", "state": "empty", "tone": "empty", "color": "gray",
            "green": False, "twistable": False,
            "label": "无一爆目标温档", "detail": "尚无正式一爆目标温档",
        }
    if in_furnace:
        return {
            "key": "crack_target", "state": "locked", "tone": "locked", "color": "red",
            "green": False, "twistable": False,
            "label": "炉内锁定·禁拧", "detail": "炉态=炉内（炉火在跑），一爆目标温档只读",
        }
    return {
        "key": "crack_target", "state": "twistable", "tone": "twistable", "color": "green",
        "green": True, "twistable": True,
        "label": "炉外可拧·绿灯", "detail": "批次未在炉内，一爆目标温档可拧",
    }


def classify_crack_targets(batch: dict | None, targets: list[dict] | None = None) -> dict[str, Any]:
    """把一爆目标读集合拆开：炉内（锁定）与可拧档两组，并给齐套灯。"""
    in_furnace = is_in_furnace(batch)
    state = furnace_state_of(batch)
    locked: list[dict[str, Any]] = []
    twistable: list[dict[str, Any]] = []
    for raw in targets or []:
        item = dict(raw)
        slot = str(item.get("slot") or CRACK_TARGET_SLOT)
        item["slot"] = slot
        item["slot_zh"] = item.get("slot_zh") or (CRACK_TARGET_SLOT_ZH if slot == CRACK_TARGET_SLOT else slot)
        item["furnace_state"] = state
        item["in_furnace"] = in_furnace
        item["twistable"] = not in_furnace
        if in_furnace:
            item["badge"] = FURNACE_IN
            item["lamp_tone"] = "locked"
            item["lamp_color"] = "red"
            locked.append(item)
        else:
            item["badge"] = "可拧"
            item["lamp_tone"] = "twistable"
            item["lamp_color"] = "green"
            twistable.append(item)
    lamp = crack_lamp(in_furnace, targets)
    return {
        "furnace_state": state,
        "in_furnace": in_furnace,
        "locked": locked,
        "in_furnace_set": locked,
        "twistable": twistable,
        "twistable_set": twistable,
        "split": {"in_furnace": locked, "locked": locked, "twistable": twistable},
        "lamp": lamp,
    }


def refusal_reason(batch: dict, requested_c: float | None = None,
                   current_c: float | None = None, seat: str = "") -> str:
    """炉内拒因文案（停在烘焙详情条 / 列表拒因列）。"""
    bn = batch.get("batch_no") or batch.get("batch_id") or batch.get("id") or "?"
    phase = batch.get("furnace_phase") or batch.get("phase") or ""
    phase_txt = f"·{phase}" if phase else ""
    cur_txt = f"，正式目标 {current_c}℃" if current_c is not None else ""
    req_txt = f"；席次 {seat or '未署名'} 申请改 {requested_c}℃" if requested_c is not None else ""
    return (
        f"CR-埃塞-05 炉内禁拧一爆目标温：批次 {bn} 炉态=炉内{phase_txt}（炉火还在跑），"
        f"正式一爆目标温档锁定{cur_txt}{req_txt}；"
        f"本闸只拦炉内拧温档，本次改写已拒、温档零改写，拒因留烘焙详情条。"
    )


def cr05_policy() -> dict[str, Any]:
    return {
        "ticket_key": "furnace_state",
        "furnace_in": FURNACE_IN,
        "furnace_out": FURNACE_OUT,
        "crack_slot": CRACK_TARGET_SLOT,
        "crack_slot_zh": CRACK_TARGET_SLOT_ZH,
        "locked_code": CRACK_LOCKED_CODE,
        "rule": "埃塞批次炉内禁拧一爆目标温；炉外计划档可拧；同窗同槽唯一，禁止并写两份。",
    }
