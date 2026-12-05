# -*- coding: utf-8 -*-
from __future__ import annotations
from db import connect, ensure_db, now_iso
from auth import ensure_users


def seed_data() -> None:
    ensure_users()
    ensure_db()
    with connect() as conn:
        # 任取第一业务表判断是否已有种子
        first = 'green_bean'
        n = conn.execute(f"SELECT COUNT(*) AS c FROM {first}").fetchone()["c"]
        if n:
            return
        conn.execute("INSERT INTO green_bean(bean_lot, origin, kg, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['BEAN-01', 'ORIG-01', 11.0, '草稿', 'seed-beans', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO roast_batch(batch_no, bean_lot, charge_kg, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['BATC-02', 'BEAN-02', 12.0, '试焙', 'seed-batches', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO roast_curve(curve_no, batch_no, ramp_c, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['CURV-03', 'BATC-03', 13.0, '待开', 'seed-curves', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO first_crack(crack_no, batch_no, crack_c, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['CRAC-04', 'BATC-04', 14.0, '未记', 'seed-cracks', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO bean_cool(cool_no, batch_no, exit_c, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['COOL-05', 'BATC-05', 15.0, '降温中', 'seed-cools', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO cup_color(cup_no, batch_no, agtron, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['CUP_-06', 'BATC-06', 16.0, '待测', 'seed-cups', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO moisture_recheck(moist_no, batch_no, pct, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['MOIS-07', 'BATC-07', 17.0, '未测', 'seed-moistures', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO pack_seal(pack_no, batch_no, bag_code, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['PACK-08', 'BATC-08', 'BAG_-08', '草稿', 'seed-packs', 'seeder', now_iso(), now_iso()])

        # ===== CR-埃塞-05 演示夹具：埃塞炉内批（炉火在跑·未稳）+ 一爆目标温档 =====
        ct = now_iso()
        conn.execute(
            "INSERT INTO green_bean(bean_lot, origin, kg, status, note, actor, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ['BEAN-ETH-05', '埃塞俄比亚·耶加雪菲', 12.0, '正式', 'CR-埃塞-05 埃塞豆·炉内曲线席', 'seeder', ct, ct])
        conn.execute(
            "INSERT INTO roast_batch(batch_no, bean_lot, charge_kg, status, note, actor, created_at, updated_at,"
            " furnace_state, furnace_phase) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ['ETH-BATC-05', 'BEAN-ETH-05', 12.0, '进行中',
             'CR-埃塞-05 炉火还在跑·炉内未稳，值班曾试图拧一爆目标温', 'seeder', ct, ct, '炉内', '未稳'])
        conn.execute(
            "INSERT INTO crack_target(target_no, batch_no, slot, slot_zh, target_c, seat, status, actor, note,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ['CTGT-ETH-05', 'ETH-BATC-05', 'first_crack', '一爆目标', 196.5, '曲线席·甲',
             '正式', 'roaster-a', '开炉前拍定的埃塞一爆目标温（炉内锁定）', ct, ct])
        conn.execute(
            "INSERT INTO roast_curve(curve_no, batch_no, ramp_c, status, note, actor, created_at, updated_at, slot)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ['CURV-ETH-05-CRK', 'ETH-BATC-05', 196.5, '正式', '一爆目标温档条',
             'roaster-a', ct, ct, 'first_crack_target'])
        conn.execute(
            "INSERT INTO first_crack(crack_no, batch_no, crack_c, status, note, actor, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ['CRAC-ETH-05', 'ETH-BATC-05', 196.0, '进行中', '一爆已响·标记详情对炉内徽章',
             'roaster-a', ct, ct])

        # 炉外计划对照批：尚未入炉，一爆目标档仍可拧（绿灯）。
        conn.execute(
            "INSERT INTO green_bean(bean_lot, origin, kg, status, note, actor, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ['BEAN-ETH-06', '埃塞俄比亚·西达摩', 10.0, '待入', 'CR-埃塞-05 对照·待开炉', 'seeder', ct, ct])
        conn.execute(
            "INSERT INTO roast_batch(batch_no, bean_lot, charge_kg, status, note, actor, created_at, updated_at,"
            " furnace_state, furnace_phase) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ['ETH-PLAN-06', 'BEAN-ETH-06', 10.0, '待开', 'CR-埃塞-05 炉外计划批·可拧温档',
             'seeder', ct, ct, '炉外', ''])
        conn.execute(
            "INSERT INTO crack_target(target_no, batch_no, slot, slot_zh, target_c, seat, status, actor, note,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ['CTGT-ETH-06', 'ETH-PLAN-06', 'first_crack', '一爆目标', 192.0, '计划席·乙',
             '草稿', 'planner', '开炉前可拧的计划一爆目标', ct, ct])
        conn.commit()
