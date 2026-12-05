/* 咖啡烘焙曲线台 · 烘焙批（CR-埃塞-05：炉内徽章 / 列表拒因 / 一爆目标闸面板） */
(function () {
  const api = "/api/batches";
  const title = "烘焙批";
  let panelCtrl = null;
  let lastRows = [];

  function esc(v) { return window.CR05 ? CR05.esc(v) : String(v == null ? "" : v); }

  function furnaceCell(row) {
    const inside = row.in_furnace != null ? !!row.in_furnace : row.furnace_state === "炉内";
    if (inside) {
      return '<span class="badge badge-in">🔥 炉内 · 锁定</span>' +
        (row.furnace_phase ? `<div class="muted" style="font-size:11px">相位：${esc(row.furnace_phase)}</div>` : "");
    }
    return '<span class="badge badge-out">⏻ 炉外 · 可拧</span>';
  }

  function renderBatchTable(rows) {
    lastRows = rows || [];
    const el = document.getElementById("data-table");
    if (!lastRows.length) { el.innerHTML = '<p class="muted">暂无数据</p>'; return; }
    el.innerHTML = `<table>
      <thead><tr>
        <th>ID</th><th>批号</th><th>豆批</th><th>状态</th><th>炉态（CR-05）</th>
        <th>装料kg</th><th>备注</th><th>最近拒因（停在烘焙详情条）</th><th>一爆目标闸</th>
      </tr></thead>
      <tbody>${lastRows.map((r) => {
        const inside = r.in_furnace != null ? !!r.in_furnace : r.furnace_state === "炉内";
        const refusal = r.last_refusal
          ? `<div class="cr05-refusal-cell" title="${esc(r.last_refusal)}${r.last_refusal_by ? "（" + esc(r.last_refusal_by) + "）" : ""}">⛔ ${esc(r.last_refusal)}</div>
             <div class="muted" style="font-size:11px">${esc(r.last_refusal_by || "")} ${esc(r.last_refusal_at || "")}</div>`
          : '<span class="muted">—</span>';
        return `<tr class="${inside ? "cr05-row-locked" : ""}">
          <td>${esc(r.id)}</td>
          <td><strong>${esc(r.batch_no)}</strong></td>
          <td>${esc(r.bean_lot)}</td>
          <td>${esc(r.status)}</td>
          <td>${furnaceCell(r)}</td>
          <td>${esc(r.charge_kg)}</td>
          <td>${esc(r.note || "")}</td>
          <td>${refusal}</td>
          <td><div class="cr05-row-actions">
            <button type="button" class="cr05-btn-mini" data-cr05-pick="${esc(r.batch_no)}">一爆目标闸</button>
          </div></td>
        </tr>`;
      }).join("")}</tbody></table>`;
    el.querySelectorAll("[data-cr05-pick]").forEach((btn) => {
      btn.addEventListener("click", () => selectBatch(btn.getAttribute("data-cr05-pick"), true));
    });
  }

  function populatePick(selected) {
    const sel = document.getElementById("cr05-batch-pick");
    if (!sel) return;
    const current = selected || sel.value;
    sel.innerHTML = lastRows.map((r) =>
      `<option value="${esc(r.batch_no)}">${esc(r.batch_no)} · ${esc(r.status || "")} · ${esc(r.furnace_state || "炉外")}${r.furnace_phase ? "·" + esc(r.furnace_phase) : ""}</option>`
    ).join("");
    if (current && lastRows.some((r) => r.batch_no === current)) sel.value = current;
  }

  function defaultRef() {
    const q = new URLSearchParams(location.search).get("ref");
    if (q) return q;
    const ethIn = lastRows.find((r) => /ETH|埃塞/i.test(r.batch_no || "") &&
      (r.in_furnace != null ? !!r.in_furnace : r.furnace_state === "炉内"));
    if (ethIn) return ethIn.batch_no;
    if (lastRows.some((r) => r.batch_no === "ETH-BATC-05")) return "ETH-BATC-05";
    return lastRows.length ? lastRows[0].batch_no : "ETH-BATC-05";
  }

  function selectBatch(ref, scroll) {
    const sel = document.getElementById("cr05-batch-pick");
    if (sel && ref) sel.value = ref;
    if (panelCtrl) panelCtrl.setRef(ref);
    if (scroll) {
      const card = document.getElementById("cr05-gate-card");
      if (card) card.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  async function refresh() {
    const rows = await CF.get(api);
    renderBatchTable(rows.items || []);
    populatePick();
    const sum = await CF.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  function bind() {
    CF.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().then(() => panelCtrl && panelCtrl.reload()).catch((e) => CF.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await CF.post(api, body);
        CF.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { CF.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await CF.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        CF.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { CF.flash(ex, true); }
    };

    const pick = document.getElementById("cr05-batch-pick");
    pick.addEventListener("change", () => selectBatch(pick.value, false));
    document.getElementById("cr05-open-curve-modal").addEventListener("click", () => {
      const ref = pick.value || defaultRef();
      location.href = "/curves.html?ref=" + encodeURIComponent(ref);
    });

    // CR-05 闸口面板（烘焙批详情条内）
    const mount = document.getElementById("cr05-panel-mount");
    if (window.CR05 && mount) {
      panelCtrl = CR05.mountPanel(mount, {
        ref: "ETH-BATC-05",
        onChanged: () => { refresh().catch(() => {}); },
      });
    }
  }

  function start() {
    bind();
    setTimeout(async () => {
      try {
        await CF.boot(title);
        await refresh();
        if (panelCtrl) panelCtrl.setRef(defaultRef());
      } catch (e) { CF.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
