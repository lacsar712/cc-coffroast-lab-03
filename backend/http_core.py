# -*- coding: utf-8 -*-
"""Framework-agnostic handlers; adapters translate Request/Response."""
from __future__ import annotations

import json
import re
from importlib import import_module
from pathlib import Path
import os

from auth import ensure_users, login, user_of
from db import ensure_db
from seed import seed_data
from session_util import COOKIE, TOKEN_HDR, current_user, require_login, require_write
from services.policy import policy_bundle
from services import GATE_MOD

FRONTEND = Path(os.environ.get("LAB_FRONTEND") or str(Path(__file__).resolve().parents[1] / "frontend"))


def boot() -> None:
    ensure_users()
    ensure_db()
    seed_data()


def json_bytes(data, status: int = 200):
    return status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8"


def html_bytes(name: str):
    path = FRONTEND / name
    if not path.is_file():
        return 404, b"not found", "text/plain"
    return 200, path.read_text(encoding="utf-8").encode("utf-8"), "text/html; charset=utf-8"


def static_bytes(rel: str):
    base = FRONTEND.resolve()
    fp = (FRONTEND / rel).resolve()
    if not str(fp).startswith(str(base)) or not fp.is_file():
        return 404, b"not found", "text/plain"
    ctype = "application/octet-stream"
    if fp.suffix == ".css":
        ctype = "text/css; charset=utf-8"
    elif fp.suffix == ".js":
        ctype = "application/javascript; charset=utf-8"
    return 200, fp.read_bytes(), ctype


def handle(method: str, path: str, body: dict | None, cookies: dict, headers: dict, path_params: dict | None = None):
    """Return (status, body_bytes, content_type, set_cookie|None, del_cookie|None, redirect|None)."""
    class R:
        pass
    req = R()
    req.cookies = cookies or {}
    req.headers = headers or {}
    req.json_body = body or {}
    req.query = {}
    if "?" in path:
        path, qs = path.split("?", 1)
        for part in qs.split("&"):
            if "=" in part:
                k, v = part.split("=", 1)
                req.query[k] = v

    path_params = path_params or {}

    def _user():
        return current_user(req)

    if method == "GET" and path == "/login":
        st, b, ct = html_bytes("login.html")
        return st, b, ct, None, None, None
    if method == "GET" and path in ("/", ""):
        if not _user():
            return 302, b"", "text/plain", None, None, "/login"
        # first page
        from services import FIRST_PAGE
        st, b, ct = html_bytes(f"{FIRST_PAGE}.html")
        return st, b, ct, None, None, None
    if method == "GET" and path.endswith(".html"):
        if not _user():
            return 302, b"", "text/plain", None, None, "/login"
        st, b, ct = html_bytes(path.lstrip("/"))
        return st, b, ct, None, None, None
    if method == "GET" and path.startswith("/static/"):
        st, b, ct = static_bytes(path[len("/static/"):])
        return st, b, ct, None, None, None

    if method == "POST" and path == "/api/login":
        token = login(str((body or {}).get("username") or ""), str((body or {}).get("password") or ""))
        if not token:
            return json_bytes({"error": "用户名或密码错误"}, 401) + (None, None, None)
        st, b, ct = json_bytes({"ok": True, "user": user_of(token), "token": token})
        return st, b, ct, (COOKIE, token), None, None
    if method == "POST" and path == "/api/logout":
        st, b, ct = json_bytes({"ok": True})
        return st, b, ct, None, COOKIE, None
    if method == "GET" and path == "/api/me":
        try:
            u = require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes({"user": u}) + (None, None, None)
    if method == "GET" and path == "/api/policy":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(policy_bundle()) + (None, None, None)

    gate = import_module(f"services.{GATE_MOD}")
    if method == "GET" and path.startswith("/api/gate/snapshot"):
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.snapshot(req.query.get("ref") or req.query.get("batch_no") or "")) + (None, None, None)
    if method == "GET" and path == "/api/gate/triage":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.triage()) + (None, None, None)
    if method == "GET" and path == "/api/gate/board":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.board()) + (None, None, None)

    # ===== CR-埃塞-05 · 炉内一爆目标温档闸（甲案：票夹炉态键 + 硬拒 + 读集合分流）=====
    from services import policy as cr_policy

    if method == "GET" and path == "/api/gate/crack-target":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.crack_target_gate(
            req.query.get("ref") or req.query.get("batch_no") or "")) + (None, None, None)

    if method == "GET" and path in (
        "/api/batches/crack-targets", "/api/batches/crack-target",
        "/api/cr05/crack-target", "/api/cr05/crack-targets",
    ):
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        bsvc = import_module("services.batches_svc")
        ref = req.query.get("ref") or req.query.get("batch_no") or ""
        return json_bytes(bsvc.crack_target_read(ref)) + (None, None, None)

    _twist_path = path in (
        "/api/batches/crack-target/twist",
        "/api/batches/crack-target",
        "/api/cr05/crack-target/twist",
        "/api/cr05/crack-target",
    ) or bool(re.fullmatch(r"/api/batches/\d+/crack-target(?:/twist)?", path))
    if method == "POST" and _twist_path:
        try:
            u = require_write(req)
        except PermissionError as e:
            return json_bytes({"error": str(e)}, 403) + (None, None, None)
        bsvc = import_module("services.batches_svc")
        body = body or {}
        path_ref = None
        m = re.fullmatch(r"/api/batches/(\d+)/crack-target(?:/twist)?", path)
        if m:
            path_ref = int(m.group(1))
        ref = body.get("batch_no") or body.get("batch_id") or body.get("id") or body.get("ref") or path_ref
        target = body.get("target_c", body.get("target", body.get("crack_target_c", body.get("temp_c"))))
        try:
            out = bsvc.twist_crack_target(
                ref, target,
                actor=u.get("username") or "dispatcher",
                seat=str(body.get("seat") or body.get("seat_no") or body.get("seat_name") or ""),
                note=str(body.get("note") or ""),
            )
        except cr_policy.CrackTargetLocked as e:
            payload = dict(getattr(e, "payload", {}) or {})
            payload.update({"error": str(e), "reason": str(e), "code": e.code, "refused": True})
            return json_bytes(payload, 409) + (None, None, None)
        except ValueError as e:
            return json_bytes({"error": str(e)}, 400) + (None, None, None)
        return json_bytes({"ok": True, **out}) + (None, None, None)

    if method == "POST" and path in ("/api/batches/furnace-state", "/api/batches/furnace", "/api/cr05/furnace-state"):
        try:
            u = require_write(req)
        except PermissionError as e:
            return json_bytes({"error": str(e)}, 403) + (None, None, None)
        bsvc = import_module("services.batches_svc")
        body = body or {}
        ref = body.get("batch_no") or body.get("batch_id") or body.get("id") or body.get("ref")
        try:
            item = bsvc.set_furnace_state(
                ref,
                body.get("furnace_state") or body.get("state") or body.get("furnace") or body.get("炉态"),
                actor=u.get("username") or "dispatcher",
                phase=body.get("furnace_phase") or body.get("phase") or "",
            )
        except ValueError as e:
            return json_bytes({"error": str(e)}, 400) + (None, None, None)
        return json_bytes({"ok": True, "item": item}) + (None, None, None)

    from services import API_MAP
    for slug, modname in API_MAP.items():
        base = f"/api/{slug}"
        if path == base and method == "GET":
            try:
                require_login(req)
            except PermissionError:
                return json_bytes({"error": "未登录"}, 401) + (None, None, None)
            svc = import_module(f"services.{modname}")
            return json_bytes({"items": svc.list_items()}) + (None, None, None)
        if path == base + "/summary" and method == "GET":
            try:
                require_login(req)
            except PermissionError:
                return json_bytes({"error": "未登录"}, 401) + (None, None, None)
            svc = import_module(f"services.{modname}")
            return json_bytes(svc.summarize()) + (None, None, None)
        if path == base and method == "POST":
            try:
                u = require_write(req)
            except PermissionError as e:
                return json_bytes({"error": str(e)}, 403) + (None, None, None)
            svc = import_module(f"services.{modname}")
            try:
                item = svc.create_item(body or {}, u["username"])
            except ValueError as e:
                return json_bytes({"error": str(e)}, 400) + (None, None, None)
            return json_bytes({"item": item}) + (None, None, None)
        if path.startswith(base + "/") and path.endswith("/status") and method == "POST":
            try:
                u = require_write(req)
            except PermissionError as e:
                return json_bytes({"error": str(e)}, 403) + (None, None, None)
            parts = path.strip("/").split("/")
            # api/{slug}/{id}/status
            try:
                item_id = int(parts[2])
            except Exception:
                return json_bytes({"error": "bad id"}, 400) + (None, None, None)
            svc = import_module(f"services.{modname}")
            try:
                item = svc.update_status(item_id, str((body or {}).get("status") or ""), u["username"])
            except ValueError as e:
                return json_bytes({"error": str(e)}, 400) + (None, None, None)
            return json_bytes({"item": item}) + (None, None, None)

    return 404, b"not found", "text/plain", None, None, None
