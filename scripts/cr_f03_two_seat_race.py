#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CR-埃塞-05 · 两席抢改一爆目标温 · 并发双请求脚本（硬编码夹具）。

用法：
    python scripts/cr_f03_two_seat_race.py [base_url]

默认打 http://127.0.0.1:13900 （本地直跑 main.py；docker 映射宿主 13902 时
可传 http://127.0.0.1:13902）。

剧本：
  A. 埃塞炉内批 ETH-RACE-05（炉内·未稳，正式目标 196.5℃）：曲线席甲/乙
     同时抢拧 201.0/202.0 —— 两请求必须双双 409 拒回，正式温档仍只有一行
     且仍是 196.5℃，炉态保持炉内，拒因停在烘焙批票夹。
  B. 炉外计划批 ETH-RACE-PLAN-06（可拧档，192.0℃）：两席并发改 198.0/199.5
     —— 两请求都成功，但唯一槽位 UPSERT 后仍只有一份温档（后写收敛）。

任一不变量破坏即退出码 1。
"""
from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:13900").rstrip("/")
USER, PWD = "dispatcher", "coffroast"

IN_BATCH = "ETH-RACE-05"
OUT_BATCH = "ETH-RACE-PLAN-06"
IN_TARGET = 196.5
OUT_TARGET = 192.0

failures: list[str] = []
lock = threading.Lock()


def report(ok: bool, msg: str) -> None:
    tag = "PASS" if ok else "FAIL"
    print(f"[{tag}] {msg}", flush=True)
    if not ok:
        with lock:
            failures.append(msg)


def call(method: str, path: str, token: str | None = None, body: dict | None = None):
    url = BASE + path
    data = json.dumps(body or {}, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json; charset=utf-8")
    if token:
        req.add_header("X-Coffroast-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return e.code, {"raw": raw}


def login() -> str:
    st, data = call("POST", "/api/login", body={"username": USER, "password": PWD})
    assert st == 200 and data.get("token"), f"登录失败 status={st} data={data}"
    print(f"[BOOT] 登录 {USER} @ {BASE}")
    return data["token"]


def ensure_batch(token: str, batch_no: str, bean: str) -> int:
    st, data = call("GET", "/api/batches", token=token)
    assert st == 200, data
    for row in data.get("items", []):
        if row.get("batch_no") == batch_no:
            return int(row["id"])
    st, data = call("POST", "/api/batches", token=token, body={
        "batch_no": batch_no, "bean_lot": bean, "charge_kg": 12.0,
        "status": "待开", "note": "CR-埃塞-05 两席抢改脚本夹具",
    })
    assert st == 200 and data.get("item"), f"建批失败 {batch_no}: {st} {data}"
    return int(data["item"]["id"])


def set_furnace(token: str, batch_no: str, state: str, phase: str = "") -> None:
    st, data = call("POST", "/api/batches/furnace-state", token=token, body={
        "batch_no": batch_no, "furnace_state": state, "furnace_phase": phase,
    })
    assert st == 200 and data.get("ok"), f"拍板炉态失败 {batch_no}={state}: {st} {data}"
    print(f"[SET ] {batch_no} 炉态 -> {state}{('·' + phase) if phase else ''}")


def twist(token: str, batch_no: str, temp: float, seat: str):
    return call("POST", "/api/batches/crack-target/twist", token=token, body={
        "batch_no": batch_no, "target_c": temp, "seat": seat,
    })


def read_set(token: str, batch_no: str) -> dict:
    st, data = call("GET", f"/api/batches/crack-targets?batch_no={batch_no}", token=token)
    assert st == 200, f"读集合失败: {st} {data}"
    return data


def race_two(token: str, batch_no: str, t1: float, t2: float, seat1: str, seat2: str):
    barrier = threading.Barrier(2)

    def one(seat: str, temp: float):
        barrier.wait(timeout=30)
        return seat, twist(token, batch_no, temp, seat)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(one, seat1, t1), pool.submit(one, seat2, t2)]
        return [f.result(timeout=60) for f in futs]


def main() -> int:
    token = login()

    # ---------- 剧本 A：炉内两席抢拧，必须双拒、零改写、不叠双份 ----------
    print("\n=== 剧本 A：埃塞炉内批两席抢拧（应双双拒回）===")
    ensure_batch(token, IN_BATCH, "BEAN-ETH-05")
    set_furnace(token, IN_BATCH, "炉外")
    st, data = twist(token, IN_BATCH, IN_TARGET, "开炉前·甲")
    report(st == 200 and data.get("ok"), f"A 预置正式目标 {IN_TARGET}℃ 成功: status={st}")
    set_furnace(token, IN_BATCH, "炉内", "未稳")

    results = race_two(token, IN_BATCH, 201.0, 202.0, "曲线席·甲", "曲线席·乙")
    for seat, (st, data) in results:
        ok = st == 409 and data.get("refused") is True and data.get("code") == "CRACK_TARGET_LOCKED_IN_FURNACE" \
            and "炉内" in str(data.get("error", "")) and "一爆目标" in str(data.get("error", ""))
        report(ok, f"A {seat} 抢拧结局 status={st} code={data.get('code')} reason={str(data.get('error'))[:80]}")

    rd = read_set(token, IN_BATCH)
    targets = rd.get("targets", [])
    report(rd.get("in_furnace") is True and rd.get("furnace_state") == "炉内",
           f"A 读集合炉态={rd.get('furnace_state')} in_furnace={rd.get('in_furnace')}")
    report(len(targets) == 1, f"A 温档行数={len(targets)}（必须为 1，禁止叠双份）")
    report(bool(targets) and abs(float(targets[0]["target_c"]) - IN_TARGET) < 1e-9,
           f"A 正式一爆目标行温度={targets[0]['target_c'] if targets else None}（必须保持 {IN_TARGET}）")
    report(rd.get("lamp", {}).get("tone") == "locked" and rd.get("lamp", {}).get("green") is False,
           f"A 齐套灯 tone={rd.get('lamp', {}).get('tone')} green={rd.get('lamp', {}).get('green')}（必须 locked/红）")
    report(len(rd.get("split", {}).get("twistable", [])) == 0, "A 可拧集合必须为空（炉内剔出）")

    st, batches = call("GET", "/api/batches", token=token)
    row = next((r for r in batches.get("items", []) if r.get("batch_no") == IN_BATCH), None)
    report(row is not None and row.get("furnace_state") == "炉内",
           f"A 烘焙列表炉态徽章={row and row.get('furnace_state')}（必须保持炉内）")
    report(bool(row and row.get("last_refusal")) and "炉内" in row["last_refusal"],
           f"A 烘焙列表读到拒因: {str(row and row.get('last_refusal'))[:90]}")

    # ---------- 剧本 B：炉外两席并发合法改温，UPSERT 收敛为一份 ----------
    print("\n=== 剧本 B：炉外计划批两席并发改温（应成功且只留一份）===")
    ensure_batch(token, OUT_BATCH, "BEAN-ETH-06")
    set_furnace(token, OUT_BATCH, "炉外")
    st, data = twist(token, OUT_BATCH, OUT_TARGET, "计划席·甲")
    report(st == 200 and data.get("ok"), f"B 预置计划目标 {OUT_TARGET}℃ 成功: status={st}")

    results = race_two(token, OUT_BATCH, 198.0, 199.5, "计划席·甲", "计划席·乙")
    for seat, (st, data) in results:
        report(st == 200 and data.get("ok") is True,
               f"B {seat} 并发改温结局 status={st} temp={data.get('item', {}).get('target_c')}")

    rd = read_set(token, OUT_BATCH)
    targets = rd.get("targets", [])
    final = float(targets[0]["target_c"]) if targets else None
    report(len(targets) == 1, f"B 并发后温档行数={len(targets)}（唯一槽位必须收敛为 1）")
    report(final in (198.0, 199.5), f"B 收敛温度={final}（应为两席之一的后写值）")
    report(rd.get("lamp", {}).get("green") is True and rd.get("lamp", {}).get("tone") == "twistable",
           f"B 齐套灯 tone={rd.get('lamp', {}).get('tone')} green={rd.get('lamp', {}).get('green')}（可拧绿）")

    print("\n" + ("=" * 60))
    if failures:
        print(f"CR-埃塞-05 两席争用脚本：{len(failures)} 项不变量被破坏 ❌")
        for f in failures:
            print("  -", f)
        return 1
    print("CR-埃塞-05 两席争用脚本：全部不变量通过 ✅（炉内双拒零改写 / 炉外并发不叠双份）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
