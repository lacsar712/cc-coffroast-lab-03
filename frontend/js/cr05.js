/* CR-埃塞-05 · 一爆目标温档炉内闸 · 三页共享组件（烘焙批 / 温升曲线弹窗 / 一爆标记核对） */
(function () {
  "use strict";

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
    ));
  }

  /** 烘焙温度统一一位小数展示（196 -> "196.0"，196.5 -> "196.5"）。 */
  function fmtC(v) {
    const n = Number(v);
    return Number.isFinite(n) ? n.toFixed(1) : esc(v);
  }

  function furnaceBadge(state, inFurnace) {
    const inside = inFurnace != null ? !!inFurnace : state === "炉内";
    if (inside) return '<span class="badge badge-in" data-cr05="badge">🔥 炉内 · 锁定</span>';
    return '<span class="badge badge-out" data-cr05="badge">⏻ 炉外 · 可拧</span>';
  }

  function lampChip(lamp) {
    lamp = lamp || {};
    const tone = lamp.tone || "empty";
    const cls = tone === "locked" ? "lamp-red" : tone === "twistable" ? "lamp-green" : "lamp-gray";
    const dot = tone === "locked" ? "dot-red" : tone === "twistable" ? "dot-green" : "dot-gray";
    return `<span class="lamp ${cls}" data-cr05="lamp"><span class="dot ${dot}"></span>${esc(lamp.label || tone || "齐套灯")}</span>`;
  }

  async function twistRaw(body) {
    const r = await fetch("/api/batches/crack-target/twist", {
      method: "POST",
      credentials: "same-origin",
      headers: CF.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(body || {}),
    });
    const data = await r.json().catch(() => ({}));
    return { status: r.status, ok: r.ok, data };
  }

  async function me() {
    try { return (await CF.get("/api/me")).user || null; } catch (_) { return null; }
  }

  function miniRows(list) {
    if (!list || !list.length) return '<p class="muted">（空）</p>';
    return '<table class="cr05-table-mini"><thead><tr><th>批号</th><th>目标槽</th><th>目标温℃</th><th>席次</th><th>徽章</th></tr></thead><tbody>' +
      list.map((t) => `<tr>
        <td>${esc(t.batch_no)}</td><td>${esc(t.slot_zh || t.slot || "一爆目标")}</td>
        <td><strong>${fmtC(t.target_c)}</strong></td><td>${esc(t.seat || "-")}</td>
        <td>${t.in_furnace ? '<span class="badge badge-in">炉内</span>' : '<span class="badge badge-out">可拧</span>'}</td>
      </tr>`).join("") + "</tbody></table>";
  }

  /**
   * 在 root 内挂载完整闸口面板。opts: { ref, onChanged }
   * 返回控制器 { setRef(ref), reload() }。
   */
  function mountPanel(root, opts) {
    opts = opts || {};
    const uid = "cr05-" + Math.random().toString(36).slice(2, 8);
    root.innerHTML = `
      <div class="cr05-panel" id="${uid}-panel">
        <div class="cr05-head">
          <strong>一爆目标温档 · 炉内闸</strong>
          <span data-role="badge"></span>
          <span data-role="lamp"></span>
        </div>
        <div class="cr05-meta muted" data-role="meta"></div>
        <div class="cr05-target-line" data-role="target"></div>
        <div class="cr05-split">
          <div><h4 class="cr05-group-title">炉内档（锁定 · 红）</h4><div data-role="locked"></div></div>
          <div><h4 class="cr05-group-title">可拧温档（炉外 · 绿）</h4><div data-role="twistable"></div></div>
        </div>
        <div class="cr05-refusal hidden" data-role="refusal" role="alert"></div>
        <form class="grid-form cr05-form" data-write-only>
          <label>批号/引用<input data-role="ref" type="text" value="${esc(opts.ref || "")}" placeholder="ETH-BATC-05" /></label>
          <label>席次<input data-role="seat" type="text" value="曲线席" /></label>
          <label>一爆目标温(℃)<input data-role="target-c" type="number" step="0.1" min="0" max="300" placeholder="196.5" /></label>
          <label>炉态拍板
            <select data-role="furnace">
              <option value="炉外">炉外（可拧）</option>
              <option value="炉内">炉内（锁定）</option>
            </select>
          </label>
          <label>炉态相位<input data-role="phase" type="text" placeholder="未稳 / 已稳" /></label>
          <button type="button" class="cr05-btn-secondary" data-role="load">读取读集合</button>
          <button type="button" data-role="furnace-btn">拍板炉态键</button>
          <button type="submit" data-role="twist-btn">拧一爆目标温</button>
        </form>
        <p class="cr05-hint muted" data-role="hint"></p>
      </div>`;

    const $ = (sel) => root.querySelector(sel);
    const els = {
      badge: $('[data-role="badge"]'), lamp: $('[data-role="lamp"]'), meta: $('[data-role="meta"]'),
      target: $('[data-role="target"]'), locked: $('[data-role="locked"]'), twistable: $('[data-role="twistable"]'),
      refusal: $('[data-role="refusal"]'), ref: $('[data-role="ref"]'), seat: $('[data-role="seat"]'),
      targetC: $('[data-role="target-c"]'), furnace: $('[data-role="furnace"]'), phase: $('[data-role="phase"]'),
      load: $('[data-role="load"]'), furnaceBtn: $('[data-role="furnace-btn"]'),
      form: root.querySelector("form"), twistBtn: $('[data-role="twist-btn"]'), hint: $('[data-role="hint"]'),
    };
    let current = null;
    let role = "dispatcher";

    function showRefusal(text) {
      if (!text) { els.refusal.classList.add("hidden"); els.refusal.textContent = ""; return; }
      els.refusal.textContent = "⛔ 拒因停在烘焙详情条：" + text;
      els.refusal.classList.remove("hidden");
    }

    async function applyRole() {
      const u = await me();
      role = u ? u.role : "observer";
      if (role !== "dispatcher") {
        root.querySelectorAll("[data-write-only] input,[data-write-only] button,select").forEach((i) => { i.disabled = true; });
        els.hint.textContent = "当前为只读账号（observer）：可查看炉内徽章与拒因，不可拍板/拧温。";
      }
    }

    function render(data) {
      current = data;
      const inside = !!data.in_furnace;
      els.badge.innerHTML = furnaceBadge(data.furnace_state, inside);
      els.lamp.innerHTML = lampChip(data.lamp);
      els.meta.textContent = `读集合 scope=${data.scope || "batch"} · slot=${data.slot_zh || "一爆目标"} · 服务=${data.service || "batches_svc.py"}`;
      const cur = data.current_target || (data.targets && data.targets[0]);
      els.target.innerHTML = cur
        ? `正式一爆目标行：<strong>${esc(cur.target_no || "")}</strong> · <strong>${fmtC(cur.target_c)}℃</strong> · 状态 ${esc(cur.status || "")} · 演员 ${esc(cur.actor || "-")}`
        : "尚无正式一爆目标温档行（炉外首次拧温会建立唯一槽位）";
      els.locked.innerHTML = miniRows((data.split && data.split.locked) || data.locked || data.in_furnace_set || []);
      els.twistable.innerHTML = miniRows((data.split && data.split.twistable) || data.twistable_set || []);
      showRefusal(data.refusal || data.last_refusal || "");
      els.furnace.value = inside ? "炉内" : "炉外";
      if (cur && els.targetC && !els.targetC.value) els.targetC.placeholder = String(cur.target_c);
      // 炉内不禁用试探按钮：让值班真的点下去，由服务端炉态闸 409 拒回并把拒因落条；
      // 只有只读角色（observer）禁用写控件（服务端另有 403 兜底）。
      const readOnly = role !== "dispatcher";
      [els.targetC, els.twistBtn, els.seat, els.ref, els.phase, els.furnace].forEach((i) => {
        if (i) i.disabled = readOnly;
      });
      els.furnaceBtn.disabled = readOnly;
      els.load.disabled = false;
      els.twistBtn.classList.toggle("cr05-btn-locked", inside && !readOnly);
      els.twistBtn.textContent = inside ? "试探拧温（炉内闸将拒 · 零改写）" : "拧一爆目标温";
      if (readOnly) {
        els.hint.textContent = "当前为只读账号（observer）：可查看炉内徽章、齐套灯与拒因，不可拍板/拧温（服务端 403 兜底）。";
      } else if (inside) {
        els.hint.textContent = "炉内未稳/在跑：本闸只拦炉内拧温档——可点「试探拧温」，请求会被 409 拒回，正式温档零改写，拒因落票夹并显示在上方红条与烘焙列表。";
      } else {
        els.hint.textContent = "炉外/计划档：一爆目标属可拧温档；同批同槽唯一写入（UPSERT），两席并发也只收敛一份。";
      }
    }

    async function reload() {
      const ref = (els.ref.value || opts.ref || "").trim();
      try {
        const data = await CF.get("/api/batches/crack-targets" + (ref ? "?batch_no=" + encodeURIComponent(ref) : ""));
        render(data);
      } catch (e) {
        els.hint.textContent = "读集合加载失败：" + (e.message || e);
      }
    }

    els.load.addEventListener("click", reload);
    els.ref.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); reload(); } });

    els.furnaceBtn.addEventListener("click", async () => {
      const ref = (els.ref.value || opts.ref || "").trim();
      if (!ref) { CF.flash("请先填写批号", true); return; }
      try {
        await CF.post("/api/batches/furnace-state", {
          batch_no: ref, furnace_state: els.furnace.value, furnace_phase: els.phase.value.trim(),
        });
        CF.flash(`炉态已拍板为「${els.furnace.value}」`, false);
        await reload();
        if (opts.onChanged) opts.onChanged();
      } catch (e) { CF.flash(e, true); }
    });

    els.form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const ref = (els.ref.value || opts.ref || "").trim();
      const temp = els.targetC.value.trim();
      if (!ref) { CF.flash("请先填写批号", true); return; }
      if (temp === "") { CF.flash("请填写一爆目标温", true); return; }
      let r;
      try {
        r = await twistRaw({ batch_no: ref, target_c: Number(temp), seat: els.seat.value.trim() });
      } catch (netErr) {
        const msg = netErr && netErr.message ? netErr.message : String(netErr);
        CF.flash("拧温请求失败：" + msg, true);
        showRefusal("请求未能到达炉态闸（网络/服务异常）：" + msg);
        return;
      }
      if (r.status === 409 || (r.data && r.data.refused)) {
        showRefusal(r.data.error || r.data.reason || "炉内禁拧");
        CF.flash(r.data.error || "炉内禁拧一爆目标温（已拒）", true);
      } else if (!r.ok) {
        CF.flash(r.data.error || ("HTTP " + r.status), true);
      } else {
        CF.flash(`一爆目标温已改写为 ${r.data.item ? r.data.item.target_c : temp}℃`, false);
        els.targetC.value = "";
        showRefusal("");
      }
      await reload();
      if (opts.onChanged) opts.onChanged();
    });

    applyRole().then(reload);
    return { setRef(ref) { els.ref.value = ref || ""; return reload(); }, reload };
  }

  /** 一爆标记页：标记详情与炉内徽章核对（只读）。 */
  async function mountCrackCrosscheck(root, defaultRef) {
    root.innerHTML = `
      <div class="cr05-panel">
        <div class="cr05-head"><strong>一爆标记详情 × 炉内徽章核对</strong><span data-role="badge"></span><span data-role="lamp"></span></div>
        <div data-role="body" class="muted">加载中…</div>
      </div>`;
    const body = root.querySelector('[data-role="body"]');
    const badge = root.querySelector('[data-role="badge"]');
    const lamp = root.querySelector('[data-role="lamp"]');
    async function check(ref) {
      body.textContent = "加载中…";
      try {
        const [gate, cracks] = await Promise.all([
          CF.get("/api/gate/crack-target?ref=" + encodeURIComponent(ref)),
          CF.get("/api/cracks"),
        ]);
        badge.innerHTML = furnaceBadge(gate.furnace_state, gate.in_furnace);
        lamp.innerHTML = lampChip(gate.lamp);
        const marks = (cracks.items || []).filter((c) => c.batch_no === ref);
        const markHtml = marks.length
          ? '<table class="cr05-table-mini"><thead><tr><th>一爆记号</th><th>批号</th><th>一爆温℃</th><th>状态</th><th>备注</th></tr></thead><tbody>' +
            marks.map((c) => `<tr><td>${esc(c.crack_no)}</td><td>${esc(c.batch_no)}</td><td>${fmtC(c.crack_c)}</td><td>${esc(c.status)}</td><td>${esc(c.note || "")}</td></tr>`).join("") +
            "</tbody></table>"
          : '<p class="muted">该批号暂无第一爆标记记录。</p>';
        const consistent = gate.in_furnace && marks.length > 0;
        body.innerHTML = `
          <p class="${consistent ? "cr05-ok" : "cr05-warn"}">${consistent
            ? "✔ 核对一致：一爆标记详情所属批次炉态为「炉内」，与烘焙批页炉内徽章、曲线席闸口红灯同源对齐。"
            : "⚠ 核对提示：炉态/标记未同时齐备（炉态=" + esc(gate.furnace_state) + "，标记数=" + marks.length + "）。"}</p>
          <p class="muted">齐套灯：${esc(gate.label || "")}；${esc(gate.detail || "")}</p>
          ${markHtml}
          <div class="cr05-refusal ${gate.refusal ? "" : "hidden"}" data-role="refusal">${gate.refusal ? "拒因：" + esc(gate.refusal) : ""}</div>`;
      } catch (e) {
        body.textContent = "核对失败：" + (e.message || e);
      }
    }
    const input = document.getElementById("cr05-crack-ref");
    const btn = document.getElementById("cr05-crack-check");
    if (input) {
      if (!input.value) input.value = defaultRef || "ETH-BATC-05";
      btn && btn.addEventListener("click", () => check(input.value.trim() || defaultRef));
      input.addEventListener("keydown", (e) => { if (e.key === "Enter") check(input.value.trim() || defaultRef); });
    }
    check((input && input.value) || defaultRef || "ETH-BATC-05");
    return { check };
  }

  window.CR05 = { esc, fmtC, furnaceBadge, lampChip, twistRaw, mountPanel, mountCrackCrosscheck };
})();
