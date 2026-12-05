# -*- coding: utf-8 -*-
from __future__ import annotations
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("COFFROAST_DATA") or "/data")
DB_PATH = DATA / "coffroast.sqlite3"


def db_path() -> Path:
    """每次连接都按当前环境变量解析，保证测试 monkeypatch 隔离生效。"""
    return Path(os.environ.get("COFFROAST_DATA") or "/data") / "coffroast.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS green_bean(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  bean_lot TEXT NOT NULL,
  origin TEXT NOT NULL,
  kg REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS roast_batch(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_no TEXT NOT NULL,
  bean_lot TEXT NOT NULL,
  charge_kg REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  furnace_state TEXT NOT NULL DEFAULT '炉外',
  furnace_phase TEXT,
  last_refusal TEXT,
  last_refusal_at TEXT,
  last_refusal_by TEXT
);
CREATE TABLE IF NOT EXISTS roast_curve(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  curve_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  ramp_c REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  slot TEXT NOT NULL DEFAULT 'ramp'
);
CREATE TABLE IF NOT EXISTS crack_target(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  target_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  slot TEXT NOT NULL DEFAULT 'first_crack',
  slot_zh TEXT NOT NULL DEFAULT '一爆目标',
  target_c REAL NOT NULL,
  seat TEXT,
  status TEXT NOT NULL DEFAULT '正式',
  actor TEXT,
  note TEXT,
  created_at TEXT,
  updated_at TEXT,
  UNIQUE(batch_no, slot)
);
CREATE TABLE IF NOT EXISTS first_crack(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  crack_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  crack_c REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS bean_cool(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cool_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  exit_c REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS cup_color(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cup_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  agtron REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS moisture_recheck(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  moist_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  pct REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS pack_seal(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pack_no TEXT NOT NULL,
  batch_no TEXT NOT NULL,
  bag_code TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL,
  role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT, row_id INTEGER, action TEXT, detail TEXT, actor TEXT, created_at TEXT
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def migrate() -> None:
    """旧库幂等补列：CR-埃塞-05 炉态票夹键 / 拒因 / 曲线槽位。"""
    with connect() as conn:
        batch_cols = _table_columns(conn, "roast_batch")
        for col, ddl in (
            ("furnace_state", "TEXT NOT NULL DEFAULT '炉外'"),
            ("furnace_phase", "TEXT"),
            ("last_refusal", "TEXT"),
            ("last_refusal_at", "TEXT"),
            ("last_refusal_by", "TEXT"),
        ):
            if col not in batch_cols:
                conn.execute(f"ALTER TABLE roast_batch ADD COLUMN {col} {ddl}")
        curve_cols = _table_columns(conn, "roast_curve")
        if "slot" not in curve_cols:
            conn.execute("ALTER TABLE roast_curve ADD COLUMN slot TEXT NOT NULL DEFAULT 'ramp'")
        conn.commit()


def ensure_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.commit()
    migrate()


def audit(table: str, row_id: int, action: str, detail: str, actor: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            (table, row_id, action, detail, actor, now_iso()),
        )
        conn.commit()
