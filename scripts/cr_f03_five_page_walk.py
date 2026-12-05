#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CR-埃塞-05 · 五页走查脚本（烘焙批 → 温升曲线 → 一爆标记 → 色泽杯测 → 含水复测）。

以真实 HTTP + 登录 Cookie 走一遍题面动线，并核对三页 CR-05 前端挂载点与
UI 实际调用的接口契约。用法：
    python scripts/cr_f03_five_page_walk.py [base_url]
默认 http://127.0.0.1:13900。任一检查失败退出码 1。
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
import http.cookiejar

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:13900").rstrip("/")
failures: list[str] = []
passes = 0


def check(ok: bool, msg: str) -> None:
    global passes
    tag = "PASS" if ok else "FAIL"
    if ok:
        passes += 1
    else:
        failures.append(msg)
    print(f"[{tag}] {msg}", flush=True)


class Client:
    def __init__(self) -> None:
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.token = ""

    def call(self, method: str, path: str, body: dict | None = None, raw: bytes | None = None):
        url = BASE + path
        data = None
        headers = {}
        if raw is not None:
            data = raw
            headers["Content-Type"] = "application/json; charset=utf-8"
        elif body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        if self.token:
            headers["X-Coffroast-Token"] = self.token
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with self.opener.open(req, timeout=30) as resp:
                content = resp.read()
                ct = resp.headers.get("Content-Type", "")
                return resp.status, content, ct
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers.get("Content-Type", "")

    def json(self, method: str, path: str, body: dict | None = None):
        st, raw, ct = self.call(method, path, body)
        try:
            return st, json.loads(raw.decode("utf-8")) if raw else {}
        except json.JSONDecodeError:
            return st, {"_raw": raw[:200].decode("utf-8", "replace")}

    def login(self, user: str, pwd: str) -> None:
        st, data = self.json("POST", "/api/login", {"username": user, "password": pwd})
        assert st == 200 and data.get("token"), f"登录 {user} 失败: {st} {data}"
        self.token = data["token"]


def page_markers(c: Client, path: str, markers: list[str], label: str) -> str:
    st, raw, ct = c.call("GET", path)
    html = raw.decode("utf-8", "replace")
    check(st == 200 and "text/html" in ct, f"{label} {path} HTTP {st} text/html")
    for m in markers:
        check(m in html, f"{label} 含 CR-05 挂载/资源标记：{m}")
    return html


def main() -> int:
    print(f"=== CR-埃塞-05 五页走查 @ {BASE} ===")
    c = Client()
    c.login("dispatcher", "coffroast")
    st, me = c.json("GET", "/api/me")
    check(st == 200 and me.get("user", {}).get("role") == "dispatcher", f"登录会话 /api/me role={me.get('user', {}).get('role')}")

    # 1) 烘焙批页：炉态徽章列 + 拒因列 + 闸口面板 + 选批 + 跳曲线席按钮 + cr05.js
    page_markers(c, "/batches.html", [
        'id="data-table"', 'id="cr05-panel-mount"', 'id="cr05-batch-pick"',
        'id="cr05-open-curve-modal"', "/static/js/cr05.js", "CR-埃塞-05",
    ], "第1站 烘焙批")

    # 2) 温升曲线页：曲线席弹窗骨架 + 挂载点 + 快速状态条
    page_markers(c, "/curves.html", [
        'id="cr05-modal"', 'id="cr05-curve-mount"', 'id="cr05-curve-open"',
        'id="cr05-curve-strip"', "/static/js/cr05.js", "曲线席弹出",
    ], "第2站 温升曲线")

    # 3) 一爆标记页：核对卡 + 批号输入 + 挂载点
    page_markers(c, "/cracks.html", [
        'id="cr05-crack-mount"', 'id="cr05-crack-ref"', 'id="cr05-crack-check"',
        "/static/js/cr05.js", "一爆标记详情对炉内徽章",
    ], "第3站 一爆标记")

    # 4/5) 色泽杯测、含水复测页可开（题面五页动线的后两站）
    page_markers(c, "/cups.html", ["色泽杯测", "/static/js/pages/cups.js"], "第4站 色泽杯测")
    page_markers(c, "/moistures.html", ["含水复测", "/static/js/pages/moistures.js"], "第5站 含水复测")

    # 静态资源
    st, js, ct = c.call("GET", "/static/js/cr05.js")
    check(st == 200 and "javascript" in ct and b"mountPanel" in js and b"mountCrackCrosscheck" in js,
          f"/static/js/cr05.js HTTP {st} {ct} 含面板/核对组件")
    st, css, ct = c.call("GET", "/static/css/coffroast.css")
    check(st == 200 and "css" in ct and b"badge-in" in css and b"lamp-red" in css and b"modal-overlay" in css,
          f"/static/css/coffroast.css HTTP {st} 含徽章/灯/弹窗样式")
    for jsf in ("pages/batches.js", "pages/curves.js", "pages/cracks.js"):
        st, raw, _ = c.call("GET", "/static/js/" + jsf)
        check(st == 200 and b"CR05" in raw, f"/static/js/{jsf} HTTP {st} 已接 CR05")

    # ---- UI 所调接口契约 + 对种子埃塞炉内批的试探改温 ----
    REF = "ETH-BATC-05"
    st, rd = c.json("GET", f"/api/batches/crack-targets?batch_no={REF}")
    check(st == 200, f"读集合 GET crack-targets?{REF} HTTP {st}")
    check(rd.get("in_furnace") is True and rd.get("furnace_state") == "炉内",
          f"种子埃塞批炉态={rd.get('furnace_state')} in_furnace={rd.get('in_furnace')}")
    lamp = rd.get("lamp") or {}
    check(lamp.get("tone") == "locked" and lamp.get("green") is False,
          f"面板齐套灯 tone={lamp.get('tone')} green={lamp.get('green')}（必须 locked/红）")
    cur = rd.get("current_target") or {}
    check(abs(float(cur.get("target_c", 0)) - 196.5) < 1e-9, f"当前正式一爆目标={cur.get('target_c')}℃（种子 196.5）")
    check(rd.get("split", {}).get("twistable") == [], "炉内批可拧集合为空")

    st, tw = c.json("POST", "/api/batches/crack-target/twist",
                    {"batch_no": REF, "target_c": 201.0, "seat": "走查·曲线席"})
    check(st == 409 and tw.get("refused") is True
          and tw.get("code") == "CRACK_TARGET_LOCKED_IN_FURNACE"
          and "炉内" in str(tw.get("error")) and "一爆目标" in str(tw.get("error")),
          f"UI 试探拧温 -> HTTP {st} code={tw.get('code')}（必须 409 炉内禁拧）")

    st, rd2 = c.json("GET", f"/api/batches/crack-targets?batch_no={REF}")
    cur2 = rd2.get("current_target") or {}
    check(abs(float(cur2.get("target_c", 0)) - 196.5) < 1e-9 and len(rd2.get("targets", [])) == 1,
          f"拒后正式行零改写：温度={cur2.get('target_c')} 行数={len(rd2.get('targets', []))}")
    check(bool(rd2.get("refusal")) and "炉内" in rd2["refusal"], f"读集合带回持久拒因: {str(rd2.get('refusal'))[:70]}")

    st, bl = c.json("GET", "/api/batches")
    row = next((r for r in bl.get("items", []) if r.get("batch_no") == REF), None)
    check(row is not None and row.get("furnace_state") == "炉内", "烘焙列表中 ETH-BATC-05 炉态仍为炉内徽章")
    check(bool(row and row.get("last_refusal")) and "炉内" in (row or {}).get("last_refusal", ""),
          f"烘焙列表读到拒因列: {str((row or {}).get('last_refusal'))[:70]}")

    st, gate = c.json("GET", f"/api/gate/crack-target?ref={REF}")
    check(st == 200 and gate.get("in_furnace") is True and gate.get("green") is False
          and bool(gate.get("label")) and bool(gate.get("detail")),
          f"一爆页核对接口 gate: tone={gate.get('tone')} label={gate.get('label')}")

    st, cr = c.json("GET", "/api/cracks")
    marks = [x for x in cr.get("items", []) if x.get("batch_no") == REF]
    check(st == 200 and len(marks) >= 1 and abs(float(marks[0].get("crack_c", 0)) - 196.0) < 1e-9,
          f"一爆标记明细含 {REF} 的 CRAC 记录 crack_c={marks[0].get('crack_c') if marks else None}")

    st, cups = c.json("GET", "/api/cups")
    check(st == 200 and isinstance(cups, dict) and "items" in cups, f"色泽杯测接口 /api/cups HTTP {st}")
    st, mois = c.json("GET", "/api/moistures")
    check(st == 200 and isinstance(mois, dict) and "items" in mois, f"含水复测接口 /api/moistures HTTP {st}")

    # ---- observer 只读角色：页面可看、写口 403 ----
    obs = Client()
    obs.login("observer", "coffroast")
    st, _raw, _ct = obs.call("GET", "/batches.html")
    check(st == 200, "observer 可打开烘焙批页（只读）")
    st, otw = obs.json("POST", "/api/batches/crack-target/twist",
                       {"batch_no": REF, "target_c": 200.0, "seat": "observer"})
    check(st == 403, f"observer 拧温被角色闸拦截 HTTP {st}（必须 403）")
    st, og = obs.json("GET", f"/api/gate/crack-target?ref={REF}")
    check(st == 200 and og.get("in_furnace") is True, "observer 可读炉内闸灯/拒因")

    print("\n" + "=" * 60)
    if failures:
        print(f"五页走查：{passes} 项通过，{len(failures)} 项失败 ❌")
        for f in failures:
            print("  -", f)
        return 1
    print(f"五页走查：全部 {passes} 项检查通过 ✅（五页可达 / CR-05 挂载齐全 / 炉内试探 409 零改写 / observer 403）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
