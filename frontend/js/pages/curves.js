/* 咖啡烘焙曲线台 · 温升曲线（CR-埃塞-05：曲线席弹出 = 一爆目标炉内闸弹窗） */
(function () {
  const api = "/api/curves";
  const title = "温升曲线";
  const cr05Ref = new URLSearchParams(location.search).get("ref") || "ETH-BATC-05";
  let panelCtrl = null;

  async function refresh() {
    const rows = await CF.get(api);
    CF.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await CF.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  async function refreshCr05Strip() {
    const strip = document.getElementById("cr05-curve-strip");
    if (!strip || !window.CR05) return;
    try {
      const g = await CF.get("/api/gate/crack-target?ref=" + encodeURIComponent(cr05Ref));
      strip.innerHTML =
        CR05.furnaceBadge(g.furnace_state, g.in_furnace) +
        CR05.lampChip(g.lamp) +
        '<span class="muted">批号 ' + CR05.esc(g.batch_no || cr05Ref) + " · " + CR05.esc(g.label || "") + "</span>" +
        (g.refusal ? '<span class="badge badge-in" title="' + CR05.esc(g.refusal) + '">⛔ 有拒因</span>' : "");
    } catch (e) {
      strip.innerHTML = '<span class="muted">闸口状态加载失败：' + CR05.esc(e.message || e) + "</span>";
    }
  }

  function openModal() {
    const modal = document.getElementById("cr05-modal");
    modal.classList.remove("hidden");
    const close = document.getElementById("cr05-modal-close");
    if (close) close.focus();
  }
  function closeModal() {
    document.getElementById("cr05-modal").classList.add("hidden");
  }

  function bindCr05() {
    const openBtn = document.getElementById("cr05-curve-open");
    const closeBtn = document.getElementById("cr05-modal-close");
    const modal = document.getElementById("cr05-modal");
    openBtn.addEventListener("click", openModal);
    closeBtn.addEventListener("click", closeModal);
    modal.addEventListener("click", (e) => { if (e.target === modal) closeModal(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !modal.classList.contains("hidden")) closeModal(); });

    const mount = document.getElementById("cr05-curve-mount");
    if (window.CR05 && mount) {
      panelCtrl = CR05.mountPanel(mount, {
        ref: cr05Ref,
        onChanged: () => { refreshCr05Strip().catch(() => {}); refresh().catch(() => {}); },
      });
    }
    refreshCr05Strip().catch((e) => CF.flash(e, true));
  }

  function bind() {
    CF.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().then(refreshCr05Strip).catch((e) => CF.flash(e, true));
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
    bindCr05();
  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await CF.boot(title); await refresh(); }
      catch (e) { CF.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
