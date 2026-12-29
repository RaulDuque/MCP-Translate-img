"use strict";
/* Painel do MCP Translate IMG (Fase 6). Todo acesso a disco passa pela ponte
   do pywebview (window.pywebview.api); nada aqui usa a rede. */

const $ = (id) => document.getElementById(id);
const S = {
  status: null, project: null, overview: null, pages: [], page: null, units: [], unit: null,
  show: "orig", zoom: 1, fit: true, job: null, jobNext: 0, jobTimer: null, natural: { w: 0, h: 0 },
};

function esc(text) {
  return String(text == null ? "" : text).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}
function fmtPct(v) { return v == null ? "—" : `${String(v).replace(".", ",")}%`; }
function toast(msg, kind) {
  const t = $("toast");
  t.textContent = msg;
  t.className = `toast show ${kind || ""}`;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.className = "toast"; }, kind === "bad" ? 6000 : 3000);
}
function confirmBox(text) {
  return new Promise((resolve) => {
    $("modal-text").textContent = text;
    $("modal").classList.remove("hidden");
    const done = (v) => { $("modal").classList.add("hidden"); resolve(v); };
    $("modal-yes").onclick = () => done(true);
    $("modal-no").onclick = () => done(false);
  });
}
async function call(name, ...args) {
  const api = window.pywebview && window.pywebview.api;
  if (!api || !api[name]) { toast(`função indisponível: ${name}`, "bad"); return null; }
  const res = await api[name](...args);
  if (!res || res.ok === false) {
    toast((res && res.error) || `falha em ${name}`, "bad");
    return null;
  }
  return res.data;
}

/* ------------------------------------------------------------ navegação */
function go(view) {
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("on", v.id === `v-${view}`));
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("on", b.dataset.view === view));
  if (view === "home") loadHome();
  if (view === "models") { loadModels(); loadGemini(); }
  if (view === "project" && S.project) loadProject();
  if (view === "editor" && S.project && !S.pages.length) loadPages();
}
document.querySelectorAll("nav button").forEach((b) => { b.onclick = () => go(b.dataset.view); });
document.querySelectorAll("[data-go]").forEach((b) => { b.onclick = () => go(b.dataset.go); });

$("theme").onchange = (e) => document.body.classList.toggle("light", e.target.checked);

/* ------------------------------------------------------------ início */
function card(k, v, cls) { return `<div class="card ${cls || ""}"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div></div>`; }

async function loadHome() {
  const st = await call("status");
  if (st) {
    S.status = st;
    $("ver").textContent = `versão ${st.version}`;
    const ocr = st.ocr_models || {};
    const mt = st.translation_packages || {};
    $("ready").innerHTML =
      card("Reconhecimento (OCR)", ocr.ready ? "pronto" : "preparar", ocr.ready ? "ok" : "warn") +
      card("Tradução", mt.ready ? `${(mt.packages || []).length} pacote(s)` : "baixar pacote", mt.ready ? "ok" : "warn") +
      card("Imagens", st.extras && st.extras.render ? "pronto" : "faltando", st.extras && st.extras.render ? "ok" : "bad") +
      card("Situação", st.ready ? "tudo pronto" : "falta preparar", st.ready ? "ok" : "warn");
    $("steps").innerHTML = st.ready ? "" :
      `<b>Antes de começar:</b> abra <a href="#" id="gomodels">Modelos</a> e prepare o que falta.`;
    const gm = $("gomodels");
    if (gm) gm.onclick = (e) => { e.preventDefault(); go("models"); };
    $("n-style").innerHTML = (st.styles || []).map((s) =>
      `<option value="${esc(s)}"${s === "pt-BR-v9" ? " selected" : ""}>${esc(s)}</option>`).join("");
  }
  const rows = await call("recent_projects");
  $("recent").innerHTML = (rows || []).map((r, i) => `
    <div class="item"><div class="grow"><b>${esc(r.name)}</b><small>${esc(r.project)}</small></div>
      ${r.exists ? "" : '<span class="tag bad">não encontrado</span>'}
      <button data-open="${i}" ${r.exists ? "" : "disabled"}>Abrir</button>
      <button data-forget="${i}" title="Tira da lista; não apaga arquivos">✕</button></div>`).join("") ||
    '<p class="hint">Nenhum projeto ainda.</p>';
  (rows || []).forEach((r, i) => {
    const o = document.querySelector(`[data-open="${i}"]`);
    if (o) o.onclick = () => openProject(r.project);
    document.querySelector(`[data-forget="${i}"]`).onclick = async () => {
      await call("forget_project", r.project); loadHome();
    };
  });
}
$("openproj").onclick = async () => {
  const dir = await call("pick_folder");
  if (dir) openProject(dir);
};

async function openProject(path) {
  const ov = await call("overview", path);
  if (!ov) return;
  S.project = ov.project; S.overview = ov; S.pages = []; S.page = null;
  $("curproj").textContent = ov.name;
  document.querySelectorAll('nav button[data-view="project"], nav button[data-view="editor"]')
    .forEach((b) => { b.disabled = false; });
  go("project");
}

/* ------------------------------------------------------------ novo projeto */
async function inspect() {
  const p = $("n-input").value.trim();
  if (!p) { $("n-input-info").textContent = ""; return; }
  const info = await call("inspect_input", p);
  $("n-input-info").textContent = info ? `${info.images} imagem(ns) encontrada(s) em ${info.name}` : "";
  if (info && !$("n-output").value) $("n-output").value = `${p.replace(/[\\/]+$/, "").replace(/\.zip$/i, "")}-traduzido`;
}
$("n-input").onchange = inspect;
$("n-input-dir").onclick = async () => { const d = await call("pick_folder"); if (d) { $("n-input").value = d; inspect(); } };
$("n-input-file").onclick = async () => { const f = await call("pick_input_file"); if (f) { $("n-input").value = f; inspect(); } };
$("n-output-dir").onclick = async () => { const d = await call("pick_folder"); if (d) $("n-output").value = d; };
$("n-to").onchange = () => {
  // As regras de estilo v9 são do português do Brasil (regra 12): outro destino usa neutral.
  const style = $("n-style");
  if ($("n-to").value !== "pt-BR" && style.value.startsWith("pt-BR")) style.value = "neutral";
  if ($("n-to").value === "pt-BR" && style.value === "neutral" && [...style.options].some((o) => o.value === "pt-BR-v9")) style.value = "pt-BR-v9";
};
$("n-engine").onchange = () => $("n-llm").classList.toggle("hidden", $("n-engine").value === "economico");
$("n-llm-server-b").onclick = async () => { const f = await call("pick_input_file"); if (f) $("n-llm-server").value = f; };
$("n-llm-model-b").onclick = async () => { const f = await call("pick_input_file"); if (f) $("n-llm-model").value = f; };
$("n-start").onclick = async () => {
  const params = {
    input: $("n-input").value.trim(), output: $("n-output").value.trim(),
    source_language: $("n-from").value, target: $("n-to").value, style: $("n-style").value,
    reading_order: $("n-order").value, ocr_profile: $("n-ocr").value,
    engine_profile: $("n-engine").value, llm_server: $("n-llm-server").value.trim(),
    llm_model: $("n-llm-model").value.trim(), llm_gpu: $("n-llm-gpu").checked,
    render_after: $("n-render").checked,
  };
  if (!params.input || !params.output) { toast("escolha a obra e a pasta de saída", "bad"); return; }
  const job = await call("start_run", params);
  if (job) {
    watchJob(job, async () => { await openProject(params.output); });
  }
};

/* ------------------------------------------------------------ tarefas */
function watchJob(job, onDone) {
  S.job = job; S.jobNext = 0; S.onJobDone = onDone;
  $("job").classList.remove("hidden");
  $("job-title").textContent = job.title;
  $("job-log").textContent = "";
  $("job-bar").className = ""; $("job-bar").style.width = "0";
  $("job-cancel").disabled = false;
  clearInterval(S.jobTimer);
  S.jobTimer = setInterval(pollJob, 700);
  pollJob();
}
async function pollJob() {
  if (!S.job) return;
  const v = await call("job", S.job.id, S.jobNext);
  if (!v) { clearInterval(S.jobTimer); return; }
  S.jobNext = v.next;
  if (v.lines.length) {
    const log = $("job-log");
    log.textContent += v.lines.join("\n") + "\n";
    log.scrollTop = log.scrollHeight;
    for (let i = v.lines.length - 1; i >= 0; i--) {
      const m = /\[(\d+)\/(\d+)\]/.exec(v.lines[i]);
      if (m) { $("job-bar").style.width = `${(100 * m[1]) / m[2]}%`; break; }
    }
    $("job-state").textContent = v.lines[v.lines.length - 1].slice(0, 120);
  }
  if (v.done) {
    clearInterval(S.jobTimer);
    $("job-cancel").disabled = true;
    const ok = v.exit_code === 0;
    $("job-bar").style.width = "100%";
    $("job-bar").className = ok ? "ok" : "bad";
    $("job-state").textContent = v.cancelled ? "cancelada" : ok ? `concluída em ${v.seconds} s` : `terminou com código ${v.exit_code}`;
    toast(`${v.title}: ${$("job-state").textContent}`, ok ? "ok" : "bad");
    if (!ok) $("job-log").classList.remove("hidden");
    const cb = S.onJobDone; S.onJobDone = null;
    if (ok && cb) cb();
  }
}
$("job-toggle").onclick = () => $("job-log").classList.toggle("hidden");
$("job-cancel").onclick = async () => { await call("cancel_job"); };
$("job-close").onclick = () => { if (!S.job || $("job-cancel").disabled) $("job").classList.add("hidden"); else toast("a tarefa ainda está rodando"); };

/* ------------------------------------------------------------ projeto */
async function loadProject() {
  const ov = await call("overview", S.project);
  if (!ov) return;
  S.overview = ov;
  $("p-title").textContent = ov.name;
  $("p-sub").textContent = ov.project;
  const m = ov.metrics || {};
  const sum = (ov.status && ov.status.summary) || {};
  $("p-cards").innerHTML =
    card("Imagens", sum.pages != null ? sum.pages : (ov.status.chapters || []).reduce((a, c) => a + (c.pages || 0), 0)) +
    card("Textos", m.units != null ? m.units : "—") +
    card("Desenhados", m.drawn != null ? m.drawn : "—") +
    card("Cobertura visual", fmtPct(m.translatable_visual_coverage), "ok") +
    card("Conclusão", fmtPct(m.completion_rate)) +
    card("Em revisão", sum.needs_review_units != null ? sum.needs_review_units : (sum.needs_review != null ? sum.needs_review : "—"), "warn");
  $("p-mode").value = ov.mode;
  $("p-inputpath").textContent = ov.input ? `originais: ${ov.input}` : "originais: não informados (a imagem original não aparece no editor)";
  $("p-sbs").textContent = ov.side_by_side ? "◫ Abrir lado a lado" : "◫ Gerar lado a lado";
  const ctx = ov.contextual || "off";
  $("p-engine").classList.toggle("hidden", ctx === "off");
  $("p-ctx").textContent = ctx;
  $("p-cascade-row").classList.toggle("hidden", ctx !== "cascade");
  const eng = ov.engine || {};
  $("p-llm-server").value = eng.llm_server || "";
  $("p-llm-model").value = eng.llm_model || "";
  $("p-cascade-model").value = eng.cascade_model || "";
  $("p-gpu").checked = !!eng.gpu;
  $("p-fallback").checked = !!eng.fallback_fast;
  const chapters = (ov.status && ov.status.chapters) || [];
  $("p-chapters").innerHTML = chapters.map((c) => `
    <div class="item"><div class="grow"><b>${esc(c.id)}</b>
      <small>${esc(c.pages)} imagem(ns)</small></div></div>`).join("") || '<p class="hint">Sem capítulos.</p>';
}
document.querySelectorAll("[data-pickto]").forEach((btn) => {
  btn.onclick = async () => { const f = await call("pick_input_file"); if (f) $(btn.dataset.pickto).value = f; };
});
$("p-engine-save").onclick = async () => {
  const r = await call("set_engine", S.project, {
    llm_server: $("p-llm-server").value.trim(), llm_model: $("p-llm-model").value.trim(),
    cascade_model: $("p-cascade-model").value.trim(), gpu: $("p-gpu").checked,
    fallback_fast: $("p-fallback").checked,
  });
  if (r) toast("motor salvo", "ok");
};
$("p-editor").onclick = () => go("editor");
$("p-resume").onclick = async () => { const j = await call("start_resume", S.project); if (j) watchJob(j, loadProject); };
$("p-render").onclick = async () => {
  const j = await call("start_render", S.project, $("p-unrev").checked);
  if (j) watchJob(j, loadProject);
};
$("p-sbs").onclick = async () => {
  if (S.overview && S.overview.side_by_side) { await call("open_path", S.overview.side_by_side); return; }
  const j = await call("start_side_by_side", S.project);
  if (j) watchJob(j, async () => { await loadProject(); if (S.overview.side_by_side) call("open_path", S.overview.side_by_side); });
};
$("p-folder").onclick = () => call("open_path", S.project);
$("p-export").onclick = async () => {
  const fmt = $("p-fmt").value;
  const dest = fmt === "images" ? await call("pick_folder") : await call("pick_save", `${S.overview.name}.${fmt}`);
  if (!dest) return;
  const j = await call("start_export", S.project, fmt, dest, $("p-confirm").checked, false);
  if (j) watchJob(j, () => call("open_path", fmt === "images" ? dest : dest.replace(/[\\/][^\\/]*$/, "")));
};
$("p-mode").onchange = async () => {
  const r = await call("set_mode", S.project, $("p-mode").value);
  if (r) toast(`modo: ${$("p-mode").selectedOptions[0].textContent}`, "ok");
};
$("p-input").onclick = async () => {
  const d = await call("pick_folder");
  if (d && await call("set_input", S.project, d)) loadProject();
};

/* ------------------------------------------------------------ editor */
function pageDot(p) {
  if (p.done) return "ok";
  if (p.render_state === "rendered" && !p.needs_review) return "ok";
  if (p.translation_state === "failed") return "bad";
  return p.needs_review ? "warn" : "";
}
async function loadPages() {
  const pages = await call("pages", S.project);
  if (!pages) return;
  S.pages = pages;
  const chapters = [...new Set(pages.map((p) => p.chapter || ""))];
  $("e-chapter").innerHTML = '<option value="*">todos os capítulos</option>' +
    chapters.map((c) => `<option value="${esc(c)}">${esc(c || "(sem capítulo)")}</option>`).join("");
  renderPageList();
  const first = pages.find((p) => !p.virtual);
  if (first && !S.page) selectPage(first.page_id);
}
function visiblePages() {
  const ch = $("e-chapter").value;
  return S.pages.filter((p) => !p.virtual && (ch === "*" || (p.chapter || "") === ch) &&
    (!$("e-pending").checked || p.needs_review || p.pending_refresh));
}
function renderPageList() {
  $("e-pagelist").innerHTML = visiblePages().map((p) => `
    <div class="pg${S.page === p.page_id ? " on" : ""}${p.done ? " done" : ""}" data-pid="${esc(p.page_id)}">
      <span class="dot ${pageDot(p)}"></span><span class="n">${$("e-chapter").value === "*" && p.chapter
        ? `<span class="ch">${esc(p.chapter)} / </span>` : ""}${esc(String(p.path).split("/").pop())}</span>
      ${p.done ? '<span class="tag done" title="concluída por você">✔ concluída</span>'
        : p.needs_review ? `<span class="tag warn">${esc(p.needs_review)}</span>` : ""}
      ${p.pending_refresh ? '<span class="tag">editada</span>' : ""}</div>`).join("");
  document.querySelectorAll(".pg").forEach((el) => { el.onclick = () => selectPage(el.dataset.pid); });
}
$("e-chapter").onchange = renderPageList;
$("e-pending").onchange = renderPageList;

async function selectPage(pid) {
  await savePending(pendingEdit());
  S.page = pid; S.unit = null;
  renderPageList();
  const p = S.pages.find((x) => x.page_id === pid);
  $("e-pagename").textContent = p ? p.path : pid;
  updateDoneButton(p);
  $("e-detail").classList.add("hidden");
  S.shapes = null; S.cuts = []; S.redraw = []; S.multi.clear(); stopPaint(); stopDraw(); drawShapes();
  const [imgs, units, cuts, redraw] = await Promise.all([call("page_images", S.project, pid),
    call("units", S.project, pid, false), call("cuts", S.project, pid), call("redraw", S.project, pid)]);
  S.units = units || [];
  S.cuts = cuts || [];
  S.redraw = redraw || [];
  updateRedrawButton();
  $("e-uncut").classList.toggle("hidden", !S.cuts.length);
  S.natural = { w: 0, h: 0 };
  $("i-orig").onload = onOrigLoad;
  $("i-orig").src = (imgs && (imgs.original || imgs.rendered)) || "";
  $("i-tr").src = (imgs && imgs.rendered) || "";
  setPreview(false);
  S.hasOriginal = !!(imgs && imgs.original);
  S.hasRendered = !!(imgs && imgs.rendered);
  $("e-noimg").textContent = imgs && !imgs.original && !imgs.rendered
    ? "Imagem indisponível: informe onde estão os originais na tela do projeto." : "";
  renderUnits();
  layout();
}
function onOrigLoad() {
  S.natural = { w: $("i-orig").naturalWidth, h: $("i-orig").naturalHeight };
  drawShapes();
  if (S.fit) fitZoom();
  layout();
}
function layout() {
  const show = S.show;
  $("w-orig").classList.toggle("hidden", show === "tr" && S.hasRendered);
  $("w-tr").classList.toggle("hidden", show === "orig" || !S.hasRendered);
  const w = S.natural.w || 800;
  const width = Math.round(w * S.zoom);
  $("w-orig").style.width = `${width}px`;
  $("w-tr").style.width = `${width}px`;
  $("e-zoom").textContent = `${Math.round(S.zoom * 100)}%`;
  drawBoxes();
}
// Aprovação gravada (valid) conta antes mesmo de aplicar a página.
function approved(u) { return u.linguistic_approved || u.approval_state === "valid"; }
function unitKind(u) {
  if (u.status === "skipped") return "skip";
  if (approved(u)) return "ok";
  return u.needs_review ? "warn" : "";
}
/* Caixa mostrada: a área do texto gravada pela pessoa (se houver), senão a do OCR. */
function polyBox(poly) {
  const xs = poly.map((p) => p[0]), ys = poly.map((p) => p[1]);
  const x = Math.min(...xs), y = Math.min(...ys);
  return { x, y, width: Math.max(...xs) - x, height: Math.max(...ys) - y };
}
function boxOf(u) {
  const area = u.visual && u.visual.fields && u.visual.fields.area;
  return area && area.length >= 3 ? polyBox(area) : u.bbox;
}
function rectPoly(b) {
  const x0 = Math.round(b.x), y0 = Math.round(b.y), x1 = Math.round(b.x + b.width), y1 = Math.round(b.y + b.height);
  return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
}
/* Mover/redimensionar a caixa do texto: grava a área (aparência) e mostra a prévia. */
async function saveTextBox(u, box, keepOffset) {
  if (!S.shapes) S.shapes = { area: null, bubble: null, removal_add: [], removal_subtract: [] };
  S.shapes.area = rectPoly(box);
  const changes = lookChanges();
  if (!keepOffset) { changes.offset = null; $("v-dx").value = ""; $("v-dy").value = ""; }
  const r = await call("set_visual", S.project, u.id, changes, visualVersion(u));
  if (!r) return;
  toast("caixa do texto salva; veja a prévia e clique em Aplicar e renderizar", "ok");
  await refreshPage();
  runPreview(true);
}
function drawBoxes() {
  const w = S.natural.w;
  const h = S.natural.h;
  if (!w || !h) { $("b-orig").innerHTML = ""; $("b-tr").innerHTML = ""; return; }
  const showExcl = S.ufilter === "excluded";
  const html = S.units.map((u, i) => {
    const b = boxOf(u);
    if (!b || excluded(u) !== showExcl || !UFILTERS[S.ufilter][1](u)) return "";
    const on = S.unit === u.id;
    return `<div class="bx ${unitKind(u)}${on ? " on" : ""}${S.multi.has(u.id) ? " multi" : ""}" data-uid="${esc(u.id)}">
      <span>${i + 1}</span>${on ? '<i class="rs" title="arraste para mudar o tamanho da caixa do texto"></i>' : ""}</div>`;
  }).join("");
  $("b-orig").innerHTML = html;
  $("b-tr").innerHTML = html; // a mesma caixa na imagem traduzida (com o deslocamento do texto)
  // A CSP (style-src 'self') bloqueia atributos style vindos de innerHTML; pelo CSSOM vale.
  document.querySelectorAll(".bx").forEach((el) => {
    const u = S.units.find((x) => x.id === el.dataset.uid);
    let b = u && boxOf(u);
    if (b && el.closest("#b-tr")) {
      const off = (u.visual && u.visual.fields && u.visual.fields.offset) || [0, 0];
      b = { x: b.x + off[0], y: b.y + off[1], width: b.width, height: b.height };
      // Faixas cortadas somem da imagem traduzida: a caixa sobe junto.
      const cuts = S.cuts || [];
      const above = cuts.filter(([, y1]) => y1 <= b.y).reduce((n, [y0, y1]) => n + y1 - y0, 0);
      const total = cuts.reduce((n, [y0, y1]) => n + y1 - y0, 0);
      if (cuts.some(([y0, y1]) => y0 < b.y + b.height && y1 > b.y)) { el.remove(); return; }
      b = { ...b, y: b.y - above, trH: h - total };
    }
    if (b) {
      const hh = b.trH || h;
      el.style.left = `${(100 * b.x) / w}%`;
      el.style.top = `${(100 * b.y) / hh}%`;
      el.style.width = `${(100 * b.width) / w}%`;
      el.style.height = `${(100 * b.height) / hh}%`;
    }
    el.onclick = (ev) => { if (!pickClick(ev, el.dataset.uid)) selectUnit(el.dataset.uid, true); };
  });
}
document.querySelectorAll("#e-show button").forEach((b) => {
  b.onclick = () => {
    S.show = b.dataset.show;
    document.querySelectorAll("#e-show button").forEach((x) => x.classList.toggle("on", x === b));
    if (S.fit) fitZoom();
    layout();
  };
});
function fitZoom() {
  // Cabe na largura da área (uma imagem, ou duas no modo lado a lado), sem ampliar.
  const area = $("e-stage").clientWidth - 40;
  const n = S.show === "both" && S.hasRendered ? 2 : 1;
  if (S.natural.w) S.zoom = Math.min(1, Math.max(0.1, (area - 12 * (n - 1)) / n / S.natural.w));
}
$("e-zoomin").onclick = () => { S.fit = false; S.zoom = Math.min(3, S.zoom * 1.25); layout(); };
$("e-zoomout").onclick = () => { S.fit = false; S.zoom = Math.max(0.1, S.zoom / 1.25); layout(); };
$("e-zoom").onclick = () => { S.fit = true; fitZoom(); layout(); };
window.addEventListener("resize", () => { if (S.fit && $("v-editor").classList.contains("on")) { fitZoom(); layout(); } });
function stepPage(d) {
  const list = visiblePages();
  const i = list.findIndex((p) => p.page_id === S.page);
  const next = list[i + d];
  if (next) selectPage(next.page_id);
}
$("e-prev").onclick = () => stepPage(-1);
$("e-next").onclick = () => stepPage(1);
$("e-approvepage").onclick = async () => {
  await savePending(pendingEdit());
  const r = await call("approve_page", S.project, S.page);
  if (r) { toast(`aprovadas: ${(r.done || []).length}; puladas: ${(r.skipped || []).length}`, "ok"); refreshPage(); }
};
function updateDoneButton(p) {
  const done = !!(p && p.done);
  $("e-done").classList.toggle("on", done);
  $("e-done").textContent = done ? "✔ Página concluída" : "🏁 Concluir página";
  $("e-done").title = done ? "Clique para desmarcar" : "Marca a página como terminada na lista de páginas (não muda a imagem)";
}
$("e-done").onclick = async () => {
  await savePending(pendingEdit());
  const p = S.pages.find((x) => x.page_id === S.page); if (!p) return;
  const r = await call("set_page_done", S.project, S.page, !p.done);
  if (!r) return;
  p.done = r.done; updateDoneButton(p); renderPageList();
  toast(r.done ? "página marcada como concluída" : "marcação de concluída retirada", "ok");
};
$("e-apply").onclick = async () => {
  // Tradução digitada e não salva: salva antes de aplicar (senão a imagem sai com a antiga).
  const u = currentUnit();
  const typed = $("d-tr").value.trim();
  if (u && !$("e-detail").classList.contains("hidden") && typed && typed !== unitText(u).trim()) {
    const saved = await call("edit_translation", S.project, u.id, typed, u.revision);
    if (!saved) return;
    toast("tradução digitada salva antes de aplicar", "ok");
  }
  const j = await call("apply_page", S.project, S.page);
  if (j) watchJob(j, async () => {
    await loadPages(); await selectPage(S.page);
    const pc = S.pendingCover; S.pendingCover = null;
    const pu = pc && S.units.find((x) => x.id === pc.id);
    if (pu) {
      const ok = await call("set_visual", S.project, pu.id, { force: true, cover: pc.cover }, visualVersion(pu));
      if (ok) { S.unit = pu.id; $("e-apply").click(); }
    }
  });
};

function unitText(u) { return u.layers.reviewed || u.layers.effective || ""; }
function renderUnits() {
  renderFilters();
  const list = S.units.filter(UFILTERS[S.ufilter][1]);
  const nExcl = S.units.filter(excluded).length;
  $("e-ucount").textContent = `${S.units.length - nExcl} balões`;
  $("e-unitlist").innerHTML = list.map((u) => {
    const i = S.units.indexOf(u) + 1;
    const tags = [];
    if (approved(u)) tags.push('<span class="tag ok">aprovada</span>');
    else if (u.needs_review) tags.push('<span class="tag warn">revisar</span>');
    if (u.status === "skipped") tags.push('<span class="tag">mantida</span>');
    if (u.preserve === true) tags.push('<span class="tag">não traduzir</span>');
    if (u.orphan) tags.push('<span class="tag bad" title="a sua correção foi feita para outra leitura do OCR e não está valendo; abra o balão e clique em Religar correção">correção órfã</span>');
    if (u.source_suspect && !approved(u) && u.status !== "reviewed") tags.push('<span class="tag bad" title="leitura do OCR duvidosa: confira e aprove; ao aprovar a marca sai">OCR suspeito</span>');
    if (u.pending_refresh) tags.push('<span class="tag">aplicar</span>');
    if (u.visual && u.visual.mark === "approved") tags.push('<span class="tag ok">visual ✔</span>');
    if (u.visual && u.visual.render_state) tags.push(`<span class="tag">${esc(u.visual.render_state)}</span>`);
    return `<div class="unit${S.unit === u.id ? " on" : ""}" data-uid="${esc(u.id)}">
      <div class="src"><input type="checkbox" class="pick" title="marcar para ação em vários balões"${S.multi.has(u.id) ? " checked" : ""}>${i}. ${esc(u.layers.ocr_corrected || u.layers.ocr_raw)}</div>
      <div class="tr">${esc(unitText(u)) || "<i>sem tradução</i>"}</div>
      <div class="tags">${tags.join("")}</div></div>`;
  }).join("");
  document.querySelectorAll(".unit").forEach((el) => {
    el.classList.toggle("multi", S.multi.has(el.dataset.uid));
    el.onclick = (ev) => {
      if (ev.target.classList.contains("pick")) { togglePick(el.dataset.uid); return; }
      if (!pickClick(ev, el.dataset.uid)) selectUnit(el.dataset.uid, false);
    };
  });
  updateMulti();
}
/* Seleção múltipla: caixinha na lista, Ctrl+clique (alternar) ou Shift+clique (intervalo),
   na lista ou na imagem. Ações em lote: excluir, não traduzir, restaurar. */
S.multi = new Set();
function togglePick(uid) {
  if (S.multi.has(uid)) S.multi.delete(uid); else S.multi.add(uid);
  S.lastPick = uid;
  renderUnits(); drawBoxes();
}
function pickClick(ev, uid) {
  if (ev.shiftKey && (S.lastPick || S.unit)) {
    const ids = [...document.querySelectorAll(".unit[data-uid]")].map((e) => e.dataset.uid);
    const a = ids.indexOf(S.lastPick || S.unit), b = ids.indexOf(uid);
    if (a >= 0 && b >= 0) {
      for (const id of ids.slice(Math.min(a, b), Math.max(a, b) + 1)) S.multi.add(id);
      S.lastPick = uid; renderUnits(); drawBoxes(); return true;
    }
  }
  if (ev.ctrlKey || ev.metaKey) {
    if (!S.multi.size && S.unit && S.unit !== uid) S.multi.add(S.unit);
    togglePick(uid); return true;
  }
  return false;
}
function updateMulti() {
  const n = S.multi.size;
  $("e-multi").classList.toggle("hidden", !n);
  $("m-count").textContent = `${n} marcado${n === 1 ? "" : "s"}:`;
  const showExcl = S.ufilter === "excluded";
  $("m-exclude").classList.toggle("hidden", showExcl);
  $("m-approve").classList.toggle("hidden", showExcl);
  $("m-force").classList.toggle("hidden", showExcl);
  $("m-preserve").classList.toggle("hidden", showExcl);
  $("m-include").classList.toggle("hidden", !showExcl);
}
function clearMulti() { S.multi.clear(); S.lastPick = null; renderUnits(); drawBoxes(); }
async function bulk(kind) {
  await savePending(pendingEdit());
  const units = S.units.filter((u) => S.multi.has(u.id));
  if (!units.length) return;
  const manual = units.filter(isManualUnit).length;
  const what = { exclude: "Excluir", preserve: "Deixar sem traduzir", include: "Restaurar", approve: "Aprovar a tradução de", force: "Forçar a tradução de" }[kind];
  const extra = kind === "exclude" && manual ? `\n${manual} criado(s) à mão será(ão) apagado(s).` : "";
  if (!(await confirmBox(`${what} ${units.length} balão(ões)? A imagem original não muda.${extra}`))) return;
  let ok = 0, fail = 0;
  for (const u of units) {
    let r;
    if (kind === "exclude" && isManualUnit(u)) r = await call("remove_unit", S.project, u.id);
    else if (kind === "exclude") r = await call("exclude", S.project, u.id, true, u.revision);
    else if (kind === "include") r = await call("exclude", S.project, u.id, false, u.revision);
    else if (kind === "approve") r = await call("approve", S.project, u.id, u.revision);
    else if (kind === "force") r = await call("set_visual", S.project, u.id, { force: true }, visualVersion(u));
    else r = await call("set_preserve", S.project, u.id, true, u.revision);
    if (r) ok++; else fail++;
  }
  S.multi.clear(); S.unit = null;
  toast(`${ok} balão(ões) alterado(s)${fail ? `, ${fail} com erro` : ""}; aplicando a página`, fail ? "bad" : "ok");
  $("e-apply").click();
}
$("m-exclude").onclick = () => bulk("exclude");
$("m-preserve").onclick = () => bulk("preserve");
$("m-approve").onclick = () => bulk("approve");
$("m-force").onclick = () => bulk("force");
$("m-include").onclick = () => bulk("include");
$("m-clear").onclick = clearMulti;
/* Filtros da lista de balões (cada um com a contagem da página). */
const notExcl = (u) => !excluded(u);
const UFILTERS = {
  all: ["Todos", notExcl, ""],
  review: ["Revisar", (u) => notExcl(u) && u.status !== "skipped" && !approved(u), "f-warn"],
  orphan: ["Correção órfã", (u) => notExcl(u) && u.orphan, "f-bad"],
  suspect: ["OCR suspeito", (u) => notExcl(u) && u.source_suspect && !approved(u) && u.status !== "reviewed", "f-bad"],
  approved: ["Aprovados", (u) => notExcl(u) && approved(u), "f-ok"],
  visual: ["Visual pendente", (u) => notExcl(u) && visualPending(u), ""],
  preserved: ["Ficou o original", (u) => notExcl(u) && (u.preserve === true || (u.visual && u.visual.render_state === "preserved")), ""],
  manual: ["Criados à mão", (u) => notExcl(u) && isManualUnit(u), ""],
  excluded: ["Excluídos", excluded, ""],
};
S.ufilter = "all";
function renderFilters() {
  $("e-ufilters").innerHTML = Object.entries(UFILTERS).map(([k, [label, fn, cls]]) => {
    const n = S.units.filter(fn).length;
    return `<button data-f="${k}" class="${cls}${S.ufilter === k ? " on" : ""}"${!n && k !== "all" && S.ufilter !== k ? " disabled" : ""}>${label}<span class="c">${n}</span></button>`;
  }).join("");
  document.querySelectorAll("#e-ufilters button").forEach((b) => {
    b.onclick = () => { S.ufilter = b.dataset.f; S.multi.clear(); renderUnits(); drawBoxes(); };
  });
  const shown = S.units.filter(UFILTERS[S.ufilter][1]);
  $("e-pickall").checked = shown.length > 0 && shown.every((u) => S.multi.has(u.id));
}
$("e-pickall").onchange = () => {
  const shown = S.units.filter(UFILTERS[S.ufilter][1]);
  if ($("e-pickall").checked) shown.forEach((u) => S.multi.add(u.id)); else S.multi.clear();
  renderUnits(); drawBoxes();
};
// "Excluir balão": detecção errada marcada pelo usuário (não é texto; fica o original).
function excluded(u) { return u.text_class === "ocr_false_positive" && u.preserve === true; }
// E6: desenhada e ainda sem aprovação visual (a linguística é independente).
function visualPending(u) {
  const st = u.visual && u.visual.render_state;
  return (st === "rendered" || st === "review") && !(u.visual && u.visual.mark === "approved");
}
function visualVersion(u) { return (u.visual && u.visual.version) || 0; }

// Texto digitado e não salvo no balão aberto. Ao trocar de balão ou de página ele
// é salvo sozinho (antes, era descartado em silêncio, e a prévia fazia parecer que
// tinha ficado).
function pendingEdit() {
  const u = currentUnit();
  if (!u || $("e-detail").classList.contains("hidden")) return null;
  const text = $("d-tr").value.trim();
  if (!text || text === unitText(u).trim()) return null;
  return { u, text, page: S.page };
}
async function savePending(p) {
  if (!p) return;
  const r = await call("edit_translation", S.project, p.u.id, p.text, p.u.revision);
  if (!r) return;
  toast(`tradução do balão ${p.u.id.split("/").pop()} salva automaticamente`, "ok");
  if (S.page !== p.page) return;
  const units = await call("units", S.project, S.page, false);
  if (units && S.page === p.page) { S.units = units; renderUnits(); drawBoxes(); }
  return true;
}
function selectUnit(uid, scroll) {
  if (uid !== S.unit) savePending(pendingEdit());
  S.unit = uid;
  const u = S.units.find((x) => x.id === uid);
  renderUnits(); drawBoxes();
  if (!u) return;
  if (scroll) {
    const el = document.querySelector(`.unit[data-uid="${CSS.escape(uid)}"]`);
    if (el) el.scrollIntoView({ block: "nearest" });
  } else {
    const bx = document.querySelector(`.bx[data-uid="${CSS.escape(uid)}"]`);
    if (bx) bx.scrollIntoView({ block: "center", inline: "nearest" });
  }
  $("e-detail").classList.remove("hidden");
  $("d-vout").classList.add("hidden"); $("d-vout").innerHTML = "";
  $("d-src").value = u.layers.ocr_corrected || u.layers.ocr_raw || "";
  $("d-tr").value = unitText(u);
  if (S.spellTr) S.spellTr();
  const b = [];
  b.push(`<span class="tag">${esc(u.translation_state)}</span>`);
  b.push(`<span class="tag ${approved(u) ? "ok" : ""}">aprovação: ${esc(u.approval_state)}</span>`);
  if (u.origin) b.push(`<span class="tag">origem: ${esc(u.origin)}</span>`);
  if (u.engine_requested) b.push(`<span class="tag">motor pedido: ${esc(u.engine_requested)}</span>`);
  if (u.orphan) b.push(`<span class="tag bad" title="O OCR leu esta região de outro jeito depois da sua correção; ela não está valendo">⚠ correção órfã</span> <button id="d-reattach" title="A minha correção continua certa para esta região">Religar correção</button>`);
  $("d-badges").innerHTML = b.join("");
  if (u.orphan) $("d-reattach").onclick = async () => {
    const r = await call("reattach", S.project, u.id, u.revision);
    if (r) { toast("correção religada; aplicando a página", "ok"); $("e-apply").click(); }
  };
  const reasons = (u.review_reasons || []).concat((u.visual && u.visual.render_reasons) || []);
  const checks = (u.linguistic_checks || []).map((c) => (typeof c === "string" ? c : c.code || c.id)).filter(Boolean);
  $("d-reasons").innerHTML = reasons.length || checks.length
    ? `<b>Motivos:</b> ${esc(reasons.concat(checks).join(" · "))}` : "";
  $("d-approve").disabled = approved(u);
  $("d-unapprove").disabled = !approved(u);
  fillLook(u);
  const vMarked = !!(u.visual && u.visual.mark === "approved");
  $("d-vapprove").disabled = vMarked;
  $("d-vunapprove").disabled = !vMarked;
  const isForced = !!(u.visual && u.visual.fields && u.visual.fields.force);
  $("d-cover").value = (u.visual && u.visual.fields && u.visual.fields.cover) || "";
  $("d-force").classList.toggle("hidden", isForced || u.preserve === true);
  $("d-unforce").classList.toggle("hidden", !isForced);
  $("d-preserve").classList.toggle("hidden", u.preserve === true);
  $("d-unpreserve").classList.toggle("hidden", u.preserve !== true || excluded(u));
  $("d-exclude").classList.toggle("hidden", excluded(u));
  $("d-include").classList.toggle("hidden", !excluded(u));
  $("d-alts").innerHTML = "";
  $("d-histlist").innerHTML = "";
  if (u.layers.machine_styled && u.layers.reviewed && u.layers.reviewed !== u.layers.machine_styled) {
    $("d-alts").innerHTML = `<div class="alt" id="d-usemachine">↺ usar a automática: ${esc(u.layers.machine_styled)}</div>`;
    $("d-usemachine").onclick = () => { $("d-tr").value = u.layers.machine_styled; };
  }
}
function currentUnit() { return S.units.find((x) => x.id === S.unit); }
async function refreshPage() {
  const units = await call("units", S.project, S.page, false);
  if (units) { S.units = units; renderUnits(); drawBoxes(); if (S.unit) selectUnit(S.unit, true); }
  const pages = await call("pages", S.project);
  if (pages) { S.pages = pages; renderPageList(); }
}
$("d-save").onclick = async () => {
  const u = currentUnit(); if (!u) return;
  const text = $("d-tr").value.trim();  // espaços nas pontas deslocam o texto no balão
  if (!text.trim()) { toast("tradução vazia", "bad"); return; }
  const r = await call("edit_translation", S.project, u.id, text, u.revision);
  if (r) {
    toast("tradução salva; a prévia já mostra o texto. Clique em Aplicar e renderizar para gravar na imagem", "ok");
    await refreshPage();
    runPreview(true);
  }
};
// E4: prévia em memória; nada é gravado. Some ao trocar de página ou aplicar.
function setPreview(on) {
  $("w-tr").classList.toggle("preview", on);
  $("e-previewtag").classList.toggle("hidden", !on);
}
// Prévia ao vivo: ao digitar a tradução ou mexer na aparência, a página é redesenhada
// em memória depois de uma pausa curta (nada é gravado). Uma de cada vez.
let liveTimer = null, liveBusy = false, liveAgain = false;
function livePreview() {
  clearTimeout(liveTimer);
  liveTimer = setTimeout(async () => {
    if (liveBusy) { liveAgain = true; return; }
    liveBusy = true;
    try { await runPreview(true); } finally {
      liveBusy = false;
      if (liveAgain) { liveAgain = false; livePreview(); }
    }
  }, 600);
}
$("d-tr").addEventListener("input", livePreview);
$("d-look").addEventListener("input", livePreview);
$("d-look").addEventListener("change", livePreview);
$("d-preview").onclick = () => runPreview(false);
async function runPreview(quiet) {
  const u = currentUnit(); if (!u || !S.page) return;
  if (!$("d-tr").value.trim()) return;
  $("d-preview").disabled = true;
  try {
    const r = await call("preview", S.project, S.page, { [u.id]: $("d-tr").value },
      $("d-look").open ? { [u.id]: lookChanges() } : null);
    if (!r) return;
    $("i-tr").src = r.image;
    S.hasRendered = true;
    setPreview(true);
    if (S.show === "orig") document.querySelector('#e-show button[data-show="both"]').click();
    else layout();
    const st = r.units[u.id] || {};
    const why = (st.reasons || []).length ? ` (${st.reasons.join(", ")})` : "";
    if (!quiet || st.state !== "rendered") {
      toast(`prévia em ${r.seconds}s: ${st.state || "?"}${why}`, st.state === "rendered" ? "ok" : "");
    }
  } finally { $("d-preview").disabled = false; }
}
/* F6-01 (E8/E9): aparência da unidade. Campo vazio = automático. */
const LOOK_NUM = ["font_size", "outline", "rotation", "line_spacing", "letter_spacing"];
async function loadFonts() {
  const fonts = await call("fonts");
  if (!fonts) return;
  $("v-font").innerHTML = '<option value="">automática</option>' +
    fonts.map((f) => `<option value="${esc(f.ref)}">${esc(f.family)} (${esc(f.license)})</option>`).join("");
}
function fillLook(u) {
  const f = (u.visual && u.visual.fields) || {};
  $("v-font").value = f.font || "";
  if (f.font && $("v-font").value !== f.font) {
    $("v-font").insertAdjacentHTML("beforeend", `<option value="${esc(f.font)}">${esc(f.font)}</option>`);
    $("v-font").value = f.font;
  }
  LOOK_NUM.forEach((k) => { $(`v-${k}`).value = f[k] ?? ""; });
  $("v-colorauto").checked = !f.color;
  $("v-color").value = f.color || "#000000";
  $("v-stroke").value = f.stroke && f.stroke !== "auto" ? f.stroke : "";
  $("v-dx").value = f.offset ? f.offset[0] : "";
  $("v-dy").value = f.offset ? f.offset[1] : "";
  $("v-lines").value = f.lines || "";
  S.shapes = {
    area: f.area || null, bubble: f.bubble || null,
    removal_add: (f.removal_add || []).slice(), removal_subtract: (f.removal_subtract || []).slice(),
  };
  stopDraw();
  drawShapes();
}
function lookChanges() {
  const out = { font: $("v-font").value || null };
  LOOK_NUM.forEach((k) => { const v = $(`v-${k}`).value.trim(); out[k] = v === "" ? null : Number(v); });
  out.color = $("v-colorauto").checked ? null : $("v-color").value;
  out.stroke = $("v-stroke").value || null;
  const dx = Number($("v-dx").value || 0), dy = Number($("v-dy").value || 0);
  out.offset = dx || dy ? [Math.round(dx), Math.round(dy)] : null;
  out.lines = $("v-lines").value.trim() ? $("v-lines").value : null;
  const sh = S.shapes || {};
  out.area = sh.area || null;
  out.bubble = sh.bubble || null;
  out.removal_add = sh.removal_add && sh.removal_add.length ? sh.removal_add : null;
  out.removal_subtract = sh.removal_subtract && sh.removal_subtract.length ? sh.removal_subtract : null;
  return out;
}

/* E9: polígonos em pixels da imagem original (área, balão, apagar, preservar). */
const SHAPE_NAMES = { area: "área do texto", bubble: "balão", removal_add: "apagar também", removal_subtract: "preservar" };
function shapeList() {
  const sh = S.shapes || {};
  const out = [];
  if (sh.area) out.push(["area", sh.area, -1]);
  if (sh.bubble) out.push(["bubble", sh.bubble, -1]);
  (sh.removal_add || []).forEach((p, i) => out.push(["removal_add", p, i]));
  (sh.removal_subtract || []).forEach((p, i) => out.push(["removal_subtract", p, i]));
  return out;
}
function drawShapes() {
  const svg = $("g-draw");
  const w = S.natural.w || 1, h = S.natural.h || 1;
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  const pts = (p) => p.map(([x, y]) => `${x},${y}`).join(" ");
  let html = shapeList().map(([k, p]) => `<polygon class="${k}" points="${pts(p)}"/>`).join("");
  // Faixas cortadas da imagem traduzida (só para ver; o original não muda).
  html += (S.cuts || []).map(([y0, y1]) => `<rect class="cut" x="0" y="${y0}" width="${w}" height="${y1 - y0}"/>`).join("");
  if (S.draw && S.draw.pts.length) html += `<polyline class="drawing" points="${pts(S.draw.pts)}"/>`;
  // Redesenhar: pinceladas (as gravadas ou as do modo pintura em andamento).
  const strokes = S.paint ? [...S.paint.strokes, ...(S.paint.cur ? [S.paint.cur] : [])] : (S.redraw || []);
  html += strokes.map((s) => s.points.length === 1
    ? `<circle class="paint" cx="${s.points[0][0]}" cy="${s.points[0][1]}" r="${s.radius}"/>`
    : `<polyline class="paint" style="stroke-width:${2 * s.radius}px" points="${pts(s.points)}"/>`).join("");
  svg.innerHTML = html;
  $("v-shapes").innerHTML = shapeList().map(([k, p, i]) =>
    `<div>${esc(SHAPE_NAMES[k])}: ${p.length} pontos <button class="small" data-del="${k}:${i}">remover</button></div>`).join("");
  document.querySelectorAll("#v-shapes [data-del]").forEach((b) => {
    b.onclick = () => {
      const [k, i] = b.dataset.del.split(":");
      if (k === "area" || k === "bubble") S.shapes[k] = null; else S.shapes[k].splice(Number(i), 1);
      drawShapes();
    };
  });
}
function stopDraw() {
  S.draw = null;
  $("g-draw").classList.remove("active");
  document.querySelectorAll("[data-draw]").forEach((b) => b.classList.remove("on"));
}
function finishDraw() {
  const d = S.draw;
  if (!d) return;
  if (d.pts.length >= 3) {
    if (d.mode === "area" || d.mode === "bubble") S.shapes[d.mode] = d.pts;
    else S.shapes[d.mode].push(d.pts);
    toast(`${SHAPE_NAMES[d.mode]} desenhada; veja a prévia e salve a aparência`, "ok");
  } else toast("um polígono precisa de pelo menos 3 pontos", "bad");
  stopDraw(); drawShapes();
}
document.querySelectorAll("[data-draw]").forEach((b) => {
  b.onclick = () => {
    if (!currentUnit()) return;
    const again = S.draw && S.draw.mode === b.dataset.draw;
    stopDraw();
    if (again) { drawShapes(); return; }
    if (S.show === "tr") document.querySelector('#e-show button[data-show="orig"]').click();
    S.draw = { mode: b.dataset.draw, pts: [] };
    b.classList.add("on");
    $("g-draw").classList.add("active");
  };
});
$("g-draw").addEventListener("click", (e) => {
  if (!S.draw) return;
  const r = $("g-draw").getBoundingClientRect();
  const x = Math.round(((e.clientX - r.left) / r.width) * S.natural.w);
  const y = Math.round(((e.clientY - r.top) / r.height) * S.natural.h);
  const last = S.draw.pts[S.draw.pts.length - 1];
  if (!last || last[0] !== x || last[1] !== y) S.draw.pts.push([x, y]);
  drawShapes();
});
$("g-draw").addEventListener("dblclick", (e) => { e.preventDefault(); finishDraw(); });
document.addEventListener("keydown", (e) => {
  if (!S.draw) return;
  if (e.key === "Enter") { e.preventDefault(); finishDraw(); }
  else if (e.key === "Escape") { e.preventDefault(); stopDraw(); drawShapes(); }
});
$("v-clearshapes").onclick = () => {
  S.shapes = { area: null, bubble: null, removal_add: [], removal_subtract: [] };
  stopDraw(); drawShapes();
};
$("v-color").oninput = () => { $("v-colorauto").checked = false; };
$("v-preview").onclick = () => { $("d-look").open = true; $("d-preview").click(); };
$("v-save").onclick = async () => {
  const u = currentUnit(); if (!u) return;
  const r = await call("set_visual", S.project, u.id, lookChanges(), visualVersion(u));
  if (r) { toast("aparência salva; aplique a página para renderizar", "ok"); refreshPage(); }
};
$("v-reset").onclick = async () => {
  const u = currentUnit(); if (!u) return;
  const clear = {};
  ["font", "color", "stroke", "offset", "lines", "area", "bubble", "removal_add", "removal_subtract", ...LOOK_NUM]
    .forEach((k) => { clear[k] = null; });
  const r = await call("set_visual", S.project, u.id, clear, visualVersion(u));
  if (r) { toast("aparência automática restaurada"); refreshPage(); }
};
// Arrastar a caixa selecionada desloca o texto (em pixels da imagem).
function boxDrag(e) {
  const el = e.target.closest(".bx.on");
  if (!el || e.button !== 0) return;
  e.preventDefault();
  const u = currentUnit();
  const resize = e.target.classList.contains("rs");
  const start = { x: e.clientX, y: e.clientY };
  const startW = el.offsetWidth, startH = el.offsetHeight;
  el.classList.add("dragging");
  const move = (ev) => {
    if (resize) {
      el.style.width = `${Math.max(12, startW + ev.clientX - start.x)}px`;
      el.style.height = `${Math.max(12, startH + ev.clientY - start.y)}px`;
    } else el.style.transform = `translate(${ev.clientX - start.x}px, ${ev.clientY - start.y}px)`;
  };
  const up = (ev) => {
    window.removeEventListener("mousemove", move);
    window.removeEventListener("mouseup", up);
    el.classList.remove("dragging"); el.style.transform = "";
    const dx = Math.round((ev.clientX - start.x) / S.zoom), dy = Math.round((ev.clientY - start.y) / S.zoom);
    if (Math.abs(dx) + Math.abs(dy) < 2 || !u) { drawBoxes(); return; }
    const b = boxOf(u);
    if (resize) {
      saveTextBox(u, { x: b.x, y: b.y, width: Math.max(10, b.width + dx), height: Math.max(10, b.height + dy) }, true);
      return;
    }
    const hasArea = u.visual && u.visual.fields && u.visual.fields.area;
    if (hasArea) { saveTextBox(u, { x: b.x + dx, y: b.y + dy, width: b.width, height: b.height }, true); return; }
    $("d-look").open = true;
    $("v-dx").value = Number($("v-dx").value || 0) + dx;
    $("v-dy").value = Number($("v-dy").value || 0) + dy;
    $("v-save").click();
    runPreview(true);
  };
  window.addEventListener("mousemove", move);
  window.addEventListener("mouseup", up);
}
$("b-orig").addEventListener("mousedown", boxDrag);
$("b-tr").addEventListener("mousedown", boxDrag);
$("d-srcsave").onclick = async () => {
  const u = currentUnit(); if (!u) return;
  const r = await call("edit_source", S.project, u.id, $("d-src").value, u.revision);
  if (r) { toast("OCR corrigido; aplique a página para traduzir de novo", "ok"); refreshPage(); }
};
$("d-approve").onclick = async () => {
  // Aprova o que está na caixa: texto digitado e não salvo é gravado antes
  // (antes, "Aprovar" aprovava o texto antigo e o digitado se perdia).
  await savePending(pendingEdit());
  const u = currentUnit(); if (!u) return;
  const r = await call("approve", S.project, u.id, u.revision);
  if (r) { toast("aprovada", "ok"); refreshPage(); }
};
$("d-unapprove").onclick = async () => {
  const u = currentUnit(); if (!u) return;
  const r = await call("unapprove", S.project, u.id, u.revision);
  if (r) { toast("aprovação retirada"); refreshPage(); }
};
$("d-retr").onclick = async () => {
  const u = currentUnit(); if (!u) return;
  const r = await call("retranslate", S.project, u.id, u.revision, $("d-engine").value || null);
  if (r) { toast("nova tradução pedida; aplique a página", "ok"); refreshPage(); }
};
$("d-hist").onclick = async () => {
  const u = currentUnit(); if (!u) return;
  const h = await call("history", S.project, u.id);
  $("d-histlist").innerHTML = (h || []).map((e) => {
    const st = e.state || {};
    const text = st.final_translation || st.source_text || e.final_translation || e.source_text || "";
    return `<div>rev. ${esc(e.revision)} · ${esc(e.at || e.time || "")} · ${esc(e.action || e.kind || "")}: ${esc(text)}` +
      `<button class="small restore" data-rev="${esc(e.revision)}">restaurar</button></div>`;
  }).join("") || "<div>sem histórico</div>";
  document.querySelectorAll("#d-histlist .restore").forEach((b) => {
    b.onclick = async () => {
      const cur = currentUnit(); if (!cur) return;
      const ok = await confirmBox(`Restaurar a versão ${b.dataset.rev}? A versão atual continua no histórico.`);
      if (!ok) return;
      const r = await call("restore", S.project, cur.id, Number(b.dataset.rev), cur.revision);
      if (r) { toast(`versão ${b.dataset.rev} restaurada; aplique a página`, "ok"); await refreshPage(); $("d-hist").click(); }
    };
  });
};
$("d-vapprove").onclick = async () => {
  await savePending(pendingEdit());
  const u = currentUnit(); if (!u) return;
  const r = await call("approve_visual", S.project, u.id, visualVersion(u));
  if (r) { toast("aprovação visual registrada", "ok"); refreshPage(); }
};
$("d-vunapprove").onclick = async () => {
  const u = currentUnit(); if (!u) return;
  const r = await call("unapprove_visual", S.project, u.id, visualVersion(u));
  if (r) { toast("aprovação visual retirada"); refreshPage(); }
};

// "Não traduzir": o balão fica com o original (decisão do usuário, reversível).
async function setPreserve(value, msg) {
  const u = currentUnit(); if (!u) return;
  const r = await call("set_preserve", S.project, u.id, value, u.revision);
  if (r) { toast(msg, "ok"); await refreshPage(); }
}
async function setForce(value) {
  const u = currentUnit(); if (!u) return;
  const cover = $("d-cover").value || null;
  const r = await call("set_visual", S.project, u.id,
    value ? { force: true, cover } : { force: null, cover: null }, visualVersion(u));
  if (!r) return;
  const how = { blur: "o texto original será desfocado", none: "a tradução vai por cima, sem fundo" }[cover]
    || "a área do texto será coberta com a cor do fundo";
  toast(value ? `forçado: ${how}; aplicando a página` : "voltou ao modo seguro; aplicando a página", "ok");
  $("e-apply").click();
}
$("d-force").onclick = () => setForce(true);
// Trocar a cobertura de um balão já forçado aplica na hora.
$("d-cover").onchange = () => {
  const u = currentUnit();
  if (u && u.visual && u.visual.fields && u.visual.fields.force) setForce(true);
};
$("d-unforce").onclick = () => setForce(false);
$("d-preserve").onclick = () => setPreserve(true, "o balão vai ficar com o original; clique em Aplicar e renderizar");
$("d-unpreserve").onclick = () => setPreserve(null, "o balão volta a ser traduzido; clique em Aplicar e renderizar");
function isManualUnit(u) { return /\/m\d{1,4}$/.test(u.id); }
async function setExcluded(value, msg) {
  const u = currentUnit(); if (!u) return;
  if (isManualUnit(u)) {
    if (!(await confirmBox("Apagar este balão criado à mão? A imagem original não muda."))) return;
    const r = await call("remove_unit", S.project, u.id);
    if (r) { toast("balão criado à mão apagado; aplicando a página", "ok"); S.unit = null; $("e-apply").click(); }
    return;
  }
  const r = await call("exclude", S.project, u.id, value, u.revision);
  if (r) { toast(msg, "ok"); await refreshPage(); }
}
$("d-exclude").onclick = () => setExcluded(true, "balão excluído (veja em \"excluídos\"); clique em Aplicar e renderizar");
$("d-include").onclick = () => setExcluded(false, "balão restaurado; clique em Aplicar e renderizar");

/* Menu do botão direito nos balões (imagem e lista): atalhos para as ações do painel.
   Cada item só "clica" no botão correspondente, com as mesmas confirmações. */
const CTX_ITEMS = [
  ["d-preview", "👁 Prévia"],
  ["d-tr", "✎ Editar tradução", "focus"],
  ["d-approve", "✔ Aprovar tradução"],
  ["d-unapprove", "Retirar aprovação"],
  ["d-vapprove", "✔ Aprovar visual"],
  ["d-vunapprove", "Retirar aprovação visual"],
  ["d-force", "⚡ Forçar tradução"],
  ["d-unforce", "↺ Não forçar"],
  ["d-preserve", "🚫 Não traduzir este balão"],
  ["d-unpreserve", "↺ Voltar a traduzir"],
  ["d-exclude", "🗑 Excluir balão"],
  ["d-include", "↺ Restaurar balão"],
  ["d-retr", "↻ Pedir nova tradução"],
  ["d-look", "🎨 Aparência (fonte, cor, posição)", "open"],
  ["d-hist", "🕘 Histórico"],
  ["e-create", "＋ Criar balão"],
];
function closeCtx() { const m = $("ctxmenu"); if (m) m.remove(); }
function openCtx(x, y, items = CTX_ITEMS) {
  closeCtx();
  const menu = document.createElement("div");
  menu.id = "ctxmenu";
  menu.className = "ctxmenu";
  for (const [id, label, how] of items) {
    const target = $(id);
    if (!target || target.classList.contains("hidden") || target.disabled) continue;
    const item = document.createElement("button");
    item.textContent = label;
    item.onclick = () => {
      closeCtx();
      if (how === "focus") { target.focus(); target.select(); }
      else if (how === "open") { target.open = true; target.scrollIntoView({ block: "nearest" }); }
      else target.click();
    };
    menu.appendChild(item);
  }
  document.body.appendChild(menu);
  const r = menu.getBoundingClientRect();
  menu.style.left = `${Math.min(x, window.innerWidth - r.width - 4)}px`;
  menu.style.top = `${Math.min(y, window.innerHeight - r.height - 4)}px`;
}
document.addEventListener("contextmenu", (ev) => {
  const el = ev.target.closest && ev.target.closest(".bx[data-uid], .unit[data-uid]");
  if (!el && ev.target.closest && ev.target.closest("#w-orig") && S.page) {
    ev.preventDefault();
    openCtx(ev.clientX, ev.clientY, [["e-create", "＋ Criar balão"]]);
    return;
  }
  if (!el) return;
  ev.preventDefault();
  if (S.multi.size > 1 && S.multi.has(el.dataset.uid)) {
    openCtx(ev.clientX, ev.clientY, [["m-approve", `✔ Aprovar ${S.multi.size} marcados`],
      ["m-force", `⚡ Forçar ${S.multi.size} marcados`],
      ["m-exclude", `🗑 Excluir ${S.multi.size} marcados`],
      ["m-preserve", `🚫 Não traduzir ${S.multi.size} marcados`],
      ["m-include", `↺ Restaurar ${S.multi.size} marcados`], ["m-clear", "Limpar seleção"]]);
    return;
  }
  selectUnit(el.dataset.uid, el.classList.contains("bx"));
  openCtx(ev.clientX, ev.clientY);
});
document.addEventListener("click", (ev) => { if (!ev.target.closest(".ctxmenu")) closeCtx(); });
document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") closeCtx(); });
window.addEventListener("blur", closeCtx);

/* 🖌 Redesenhar: pinceladas em pixels da imagem original; o fundo é reconstruído
   ali na próxima renderização (IA local configurada ou reconstrução comum). */
function updateRedrawButton() {
  const n = (S.redraw || []).length;
  $("e-redraw").textContent = n ? `🖌 Redesenhar (${n})` : "🖌 Redesenhar";
}
function stopPaint() {
  S.paint = null;
  $("e-paintbar").classList.add("hidden");
  $("e-redraw").classList.remove("on");
  $("g-draw").classList.remove("painting");
  if (!S.draw && !S.create) $("g-draw").classList.remove("active");
}
$("e-redraw").onclick = () => {
  if (!S.page) return;
  if (S.paint) { stopPaint(); drawShapes(); return; }
  stopDraw(); if (S.create) stopCreate();
  if (S.show === "tr") document.querySelector('#e-show button[data-show="orig"]').click();
  S.paint = { strokes: JSON.parse(JSON.stringify(S.redraw || [])), cur: null };
  $("e-paintbar").classList.remove("hidden");
  $("e-redraw").classList.add("on");
  $("g-draw").classList.add("active", "painting");
  drawShapes();
  call("inpainting", S.project).then((r) => {
    if (!r) return;
    $("e-ai").checked = r.provider === "migan";
    $("e-ai").disabled = !r.migan_installed && r.provider !== "migan";
    $("e-ai").parentElement.title = r.migan_installed ? $("e-ai").parentElement.title : "MI-GAN não está preparado neste computador";
  });
};
$("e-ai").onchange = async () => {
  const r = await call("set_inpainting", S.project, $("e-ai").checked ? "migan" : "none");
  if (!r) { $("e-ai").checked = !$("e-ai").checked; return; }
  toast(r.provider === "migan" ? "IA local ligada para este projeto (vale a partir da próxima renderização)" : "IA local desligada para este projeto", "ok");
};
$("e-brush").oninput = () => { $("e-brushv").textContent = $("e-brush").value; };
$("e-paint-undo").onclick = () => { if (S.paint) { S.paint.strokes.pop(); drawShapes(); } };
$("e-paint-clear").onclick = () => { if (S.paint) { S.paint.strokes = []; drawShapes(); } };
$("e-paint-cancel").onclick = () => { stopPaint(); drawShapes(); };
$("e-paint-save").onclick = async () => {
  if (!S.paint) return;
  const strokes = S.paint.strokes;
  const r = await call("set_redraw", S.project, S.page, strokes);
  if (!r) return;
  S.redraw = r.redraw; stopPaint(); updateRedrawButton(); drawShapes();
  toast(strokes.length ? "redesenho gravado; aplicando a página" : "redesenho removido; aplicando a página", "ok");
  $("e-apply").click();
};
function endStroke() {
  if (!S.paint || !S.paint.cur) return;
  if (S.paint.strokes.length >= 256) toast("limite de 256 traços por página", "bad");
  else S.paint.strokes.push(S.paint.cur);
  S.paint.cur = null; drawShapes();
}
$("g-draw").addEventListener("mousedown", (e) => {
  if (!S.paint || e.button !== 0) return;
  e.preventDefault();
  S.paint.cur = { radius: Number($("e-brush").value), points: [imgPoint(e)] };
  drawShapes();
});
$("g-draw").addEventListener("mousemove", (e) => {
  const c = S.paint && S.paint.cur;
  if (!c) return;
  const p = imgPoint(e), last = c.points[c.points.length - 1];
  if (Math.hypot(p[0] - last[0], p[1] - last[1]) < Math.max(2, c.radius / 3) || c.points.length >= 4000) return;
  c.points.push(p); drawShapes();
});
$("g-draw").addEventListener("mouseup", endStroke);
$("g-draw").addEventListener("mouseleave", endStroke);
document.addEventListener("keydown", (e) => {
  if (!S.paint) return;
  if (e.key === "Escape") { e.preventDefault(); stopPaint(); drawShapes(); }
  else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); $("e-paint-undo").click(); }
});

/* 🧽 Clean: versão limpa do capítulo (sem texto), em <projeto>/clean. */
$("e-clean").onclick = async () => {
  if (!S.project) return;
  const level = $("e-clevel").value;
  const what = level === "baloes" ? "o texto dos balões" : "o texto dos balões e as onomatopeias";
  if (!(await confirmBox(`Gerar a versão limpa do capítulo, apagando ${what}?\nSai na pasta "clean" do projeto; o original não muda. Onde o fundo não dá para limpar com segurança, o texto fica (lista em clean/limpeza.md). Os traços do Redesenhar também valem.`))) return;
  const j = await call("start_clean", S.project, level);
  if (j) watchJob(j, () => call("open_path", `${S.project}/clean`));
};

/* 📦 Exportar capítulo: renderiza o que mudou e exporta. */
$("e-export").onclick = async () => {
  if (!S.project) return;
  await savePending(pendingEdit());
  const fmt = $("e-fmt").value;
  const name = (S.overview && S.overview.name) || "capitulo";
  const dest = fmt === "images" ? await call("pick_folder") : await call("pick_save", `${name}.${fmt}`);
  if (!dest) return;
  const what = fmt === "images" ? "numa pasta de imagens (a pasta precisa estar vazia)" : `como ${fmt.toUpperCase()}`;
  if (!(await confirmBox(`Exportar o capítulo traduzido ${what}?\n${dest}\n\nAntes, as páginas que mudaram são renderizadas de novo. Balões ainda não revisados vão do jeito que aparecem na imagem traduzida.`))) return;
  const j = await call("start_render", S.project, false);
  if (!j) return;
  watchJob(j, async () => {
    const k = await call("start_export", S.project, fmt, dest, true, fmt !== "images");
    if (k) watchJob(k, () => {
      toast("capítulo exportado", "ok");
      call("open_path", fmt === "images" ? dest : dest.replace(/[\\/][^\\/]*$/, ""));
    });
  });
};

/* Criar balão: arrastar um retângulo na imagem original; ler pelo OCR ou escrever. */
$("e-create").onclick = () => {
  if (!S.page) return;
  stopDraw();
  if (S.show === "tr") document.querySelector('#e-show button[data-show="orig"]').click();
  S.create = { start: null, box: null };
  $("e-create").classList.add("on");
  $("g-draw").classList.add("active");
  toast("arraste um retângulo na imagem original sobre a área do novo balão (Esc cancela)");
};
function stopCreate() {
  S.create = null;
  $("e-create").classList.remove("on");
  $("e-cut").classList.remove("on");
  if (!S.draw) $("g-draw").classList.remove("active");
  drawShapes();
}
function imgPoint(e) {
  const r = $("g-draw").getBoundingClientRect();
  return [Math.max(0, Math.min(S.natural.w, Math.round(((e.clientX - r.left) / r.width) * S.natural.w))),
          Math.max(0, Math.min(S.natural.h, Math.round(((e.clientY - r.top) / r.height) * S.natural.h)))];
}
$("e-cut").onclick = () => {
  if (!S.page) return;
  if (!S.hasOriginal) { toast("informe a pasta dos originais na tela do projeto para cortar", "bad"); return; }
  $("e-create").click();
  S.create.cut = true;
  $("e-create").classList.remove("on"); $("e-cut").classList.add("on");
  toast("arraste de cima para baixo sobre a faixa que sai da imagem traduzida (Esc cancela)");
};
$("e-uncut").onclick = async () => {
  if (!(await confirmBox("Desfazer todos os cortes desta página? A imagem traduzida volta ao tamanho original."))) return;
  const r = await call("set_cuts", S.project, S.page, []);
  if (r) { S.cuts = []; drawShapes(); toast("cortes desfeitos; aplicando a página", "ok"); $("e-apply").click(); }
};
async function finishCut(b) {
  const y0 = b.y, y1 = b.y + b.height;
  const ok = await confirmBox(`Cortar a faixa de ${y0} a ${y1} px (${y1 - y0} px de altura, largura inteira) da imagem traduzida?\nO original não muda e dá para desfazer.`);
  stopCreate();
  if (!ok) return;
  const r = await call("set_cuts", S.project, S.page, [...(S.cuts || []), [y0, y1]]);
  if (!r) return;
  S.cuts = r.cuts; drawShapes();
  $("e-uncut").classList.remove("hidden");
  toast("faixa cortada; aplicando a página", "ok");
  $("e-apply").click();
}
$("g-draw").addEventListener("mousedown", (e) => {
  if (!S.create || e.button !== 0) return;
  e.preventDefault();
  S.create.start = imgPoint(e);
});
$("g-draw").addEventListener("mousemove", (e) => {
  if (!S.create || !S.create.start) return;
  const [x0, y0] = S.create.start, [x1, y1] = imgPoint(e);
  S.create.box = { x: Math.min(x0, x1), y: Math.min(y0, y1), width: Math.abs(x1 - x0), height: Math.abs(y1 - y0) };
  drawShapes();
  const b = S.create.box;
  if (S.create.cut) {
    $("g-draw").insertAdjacentHTML("beforeend",
      `<rect class="cut" x="0" y="${b.y}" width="${S.natural.w}" height="${b.height}"/>`);
    return;
  }
  $("g-draw").insertAdjacentHTML("beforeend",
    `<polygon class="area" points="${b.x},${b.y} ${b.x + b.width},${b.y} ${b.x + b.width},${b.y + b.height} ${b.x},${b.y + b.height}"/>`);
});
$("g-draw").addEventListener("mouseup", () => {
  if (!S.create || !S.create.start) return;
  const b = S.create.box;
  S.create.start = null;
  if (S.create.cut) {
    if (!b || b.height < 2) { toast("faixa pequena demais; arraste de novo", "bad"); return; }
    finishCut(b);
    return;
  }
  if (!b || b.width < 4 || b.height < 4) { toast("área pequena demais; arraste de novo", "bad"); return; }
  $("c-size").textContent = `(${b.width}×${b.height} px)`;
  $("c-text").value = "";
  $("cmodal").classList.remove("hidden");
  $("c-text").focus();
});
async function createUnit(mode) {
  const b = S.create && S.create.box; if (!b) return;
  const text = $("c-text").value;
  if (mode === "manual" && !text.trim()) { toast("escreva o texto do balão", "bad"); return; }
  $("cmodal").classList.add("hidden");
  toast(mode === "ocr" ? "lendo a área com o OCR…" : "criando o balão…");
  const r = await call("create_unit", S.project, S.page, b, mode, text);
  stopCreate();
  if (!r) return;
  toast(mode === "ocr" ? `lido: "${r.source}"; aplicando a página` : "balão criado; aplicando a página", "ok");
  S.unit = r.unit_id;
  // A cobertura só pode ser gravada depois que o balão existir (após aplicar).
  const cover = $("c-cover").value;
  if (cover) S.pendingCover = { id: r.unit_id, cover };
  $("e-apply").click();
}
$("c-ocr").onclick = () => createUnit("ocr");
$("c-manual").onclick = () => createUnit("manual");
$("c-cancel").onclick = () => { $("cmodal").classList.add("hidden"); stopCreate(); };
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && S.create) { $("cmodal").classList.add("hidden"); stopCreate(); }
});

/* E13: buscar e substituir no projeto inteiro, com prévia e confirmação. */
$("e-find").onclick = () => { $("e-findbox").classList.toggle("hidden"); $("f-needle").focus(); };
function markHits(text, needle, cased) {
  if (!needle) return esc(text);
  const hay = cased ? text : text.toLowerCase();
  const key = cased ? needle : needle.toLowerCase();
  let out = "", i = 0, j;
  while ((j = hay.indexOf(key, i)) >= 0) { out += esc(text.slice(i, j)) + `<mark>${esc(text.slice(j, j + key.length))}</mark>`; i = j + key.length; }
  return out + esc(text.slice(i));
}
$("f-search").onclick = async () => {
  const needle = $("f-needle").value, cased = $("f-case").checked;
  const hits = needle ? await call("search", S.project, needle, cased) : [];
  if (hits === null || hits === undefined) return;
  $("f-results").innerHTML = hits.length ? hits.map((h) =>
    `<label class="hit"><input type="checkbox" checked value="${esc(h.id)}"><span><b>${esc(h.id)}</b>: ${markHits(h.text, needle, cased)}</span></label>`).join("")
    : "<div>nenhuma ocorrência</div>";
  $("f-replace").disabled = !hits.length;
};
$("f-replace").onclick = async () => {
  const ids = [...document.querySelectorAll("#f-results input:checked")].map((x) => x.value);
  if (!ids.length) { toast("nenhuma ocorrência marcada", "bad"); return; }
  const needle = $("f-needle").value, repl = $("f-repl").value;
  const ok = await confirmBox(`Substituir "${needle}" por "${repl}" em ${ids.length} unidade(s)? Cada troca fica no histórico e a aprovação delas é retirada.`);
  if (!ok) return;
  const r = await call("replace", S.project, needle, repl, ids, $("f-case").checked);
  if (r) {
    toast(`trocadas: ${r.done.length}; puladas: ${r.skipped.length}; conflitos: ${r.conflicts.length}`, r.partial ? "" : "ok");
    $("f-results").innerHTML = ""; $("f-replace").disabled = true; refreshPage();
  }
};

document.addEventListener("keydown", (e) => {
  if (!$("v-editor").classList.contains("on")) return;
  if (e.key === "PageDown") { e.preventDefault(); stepPage(1); }
  else if (e.key === "PageUp") { e.preventDefault(); stepPage(-1); }
  else if (e.ctrlKey && e.key.toLowerCase() === "s") { e.preventDefault(); $("d-save").click(); }
  else if (e.ctrlKey && e.key === "Enter") { e.preventDefault(); $("d-approve").click(); }
  else if (e.ctrlKey && e.key.toLowerCase() === "p") { e.preventDefault(); $("d-preview").click(); }
  else if (e.altKey && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    e.preventDefault();
    const i = S.units.findIndex((u) => u.id === S.unit);
    const next = S.units[Math.max(0, Math.min(S.units.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))];
    if (next) selectUnit(next.id, true);
  }
});

/* ------------------------------------------------------------ modelos */
function mib(n) { return n ? `${Math.round(n / 2 ** 20)} MB` : "—"; }
async function loadModels() {
  const m = await call("models");
  if (!m) return;
  $("m-dir").textContent = m.models_dir;
  $("m-ocr").innerHTML = Object.entries(m.ocr).map(([name, p]) => `
    <div class="item"><div class="grow"><b>${esc(name)}</b><small>${esc(p.description)}</small></div>
      ${p.ready ? '<span class="tag ok">pronto</span>' : `<button data-ocr="${esc(name)}">Preparar</button>`}</div>`).join("");
  document.querySelectorAll("[data-ocr]").forEach((b) => {
    b.onclick = async () => {
      const name = b.dataset.ocr;
      const ok = await confirmBox(name === "korean"
        ? "Baixar o modelo de OCR coreano (13,5 MB)? O arquivo é conferido por SHA-256."
        : "Preparar o OCR multilíngue? Ele é copiado do pacote instalado, sem internet.");
      if (!ok) return;
      const j = await call("start_prepare_ocr", name);
      if (j) watchJob(j, loadModels);
    };
  });
  $("m-tr").querySelector("tbody").innerHTML = m.translation.map((p) => `
    <tr><td><b>${esc(p.key)}</b></td><td>${esc(p.source)} → ${esc(p.target)}</td><td>${mib(p.size)}</td>
      <td>${esc(p.license)} ${p.license_verified ? "" : '<span class="tag bad">não verificada</span>'}</td>
      <td>${esc(p.quality_note || "")}</td>
      <td>${p.installed ? '<span class="tag ok">instalado</span>' : p.supported === false ? '<span class="tag">não suportado</span>'
        : `<button data-pkg="${esc(p.key)}">Baixar</button>`}</td></tr>`).join("");
  document.querySelectorAll("[data-pkg]").forEach((b) => {
    b.onclick = async () => {
      const p = m.translation.find((x) => x.key === b.dataset.pkg);
      const ok = await confirmBox(`Baixar o pacote ${p.key} (${p.source} → ${p.target}, ${mib(p.size)})?\n` +
        `Licença: ${p.license}${p.license_verified ? "" : " (NÃO verificada)"}.\nO arquivo é conferido por SHA-256.`);
      if (!ok) return;
      const j = await call("start_prepare_translation", p.key);
      if (j) watchJob(j, loadModels);
    };
  });
}

/* ------------------------------------------------------------ partida */
window.addEventListener("pywebviewready", async () => {
  loadHome();
  loadFonts();
  const cur = await call("current_job");
  if (cur && !cur.done) watchJob(cur);
});

/* Ortografia: o sublinhado vermelho e as sugestões do botão direito vêm do corretor
   do próprio Windows (spellcheck pt-BR). Aqui, uma lista local de acentos esquecidos
   ("ja" → "já") aparece como sugestão embaixo da caixa; só troca se a pessoa clicar. */
const ACCENTS = {
  ja: "já", nao: "não", voce: "você", voces: "vocês", entao: "então", tambem: "também",
  alem: "além", porem: "porém", so: "só", ate: "até", ninguem: "ninguém", alguem: "alguém",
  ta: "tá", la: "lá", ca: "cá", sera: "será", estao: "estão", sao: "são", tao: "tão",
  mao: "mão", maos: "mãos", chao: "chão", pao: "pão", cao: "cão", mae: "mãe", maes: "mães",
  irmao: "irmão", irmaos: "irmãos", tres: "três", agua: "água", ultimo: "último",
  ultima: "última", unico: "único", unica: "única", rapido: "rápido", rapida: "rápida",
  possivel: "possível", impossivel: "impossível", facil: "fácil", dificil: "difícil",
  otimo: "ótimo", otima: "ótima", policia: "polícia", familia: "família", historia: "história",
  ola: "olá", serio: "sério", proximo: "próximo", proxima: "próxima",
  numero: "número", alias: "aliás", atras: "atrás", apos: "após", heroi: "herói", herois: "heróis",
  pe: "pé", pes: "pés", fe: "fé", ve: "vê", le: "lê", ingles: "inglês", portugues: "português", mes: "mês", ruido: "ruído",
  saida: "saída", inicio: "início", magico: "mágico", magica: "mágica", espirito: "espírito",
  demonio: "demônio", demonios: "demônios", coracao: "coração", missao: "missão", decisao: "decisão", visao: "visão", vc: "você", vcs: "vocês", pq: "porque", tb: "também", tbm: "também",
};
function accentFix(word) {
  const low = word.toLowerCase();
  let fix = Object.prototype.hasOwnProperty.call(ACCENTS, low) ? ACCENTS[low] : null;
  if (!fix && /..cao$/.test(low)) fix = low.replace(/cao$/, "ção");
  else if (!fix && /..coes$/.test(low)) fix = low.replace(/coes$/, "ções");
  if (!fix || fix === low) return null;
  if (word === word.toUpperCase() && word.length > 1) return fix.toUpperCase();
  if (word[0] === word[0].toUpperCase()) return fix[0].toUpperCase() + fix.slice(1);
  return fix;
}
function spellSuggestions(text) {
  const seen = new Map();
  for (const m of text.matchAll(/[A-Za-zÀ-ÿ]+/g)) {
    const fix = accentFix(m[0]);
    if (fix && !seen.has(m[0])) seen.set(m[0], fix);
  }
  return [...seen.entries()];
}
function attachSpell(areaId, boxId) {
  const area = $(areaId), box = $(boxId);
  const replaceWord = (from, to) => {
    const re = new RegExp(`(^|[^A-Za-zÀ-ÿ])${from}(?=[^A-Za-zÀ-ÿ]|$)`, "g");
    area.value = area.value.replace(re, (_m, pre) => pre + to);
    area.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const update = () => {
    const list = spellSuggestions(area.value);
    box.classList.toggle("hidden", !list.length);
    if (!list.length) { box.innerHTML = ""; return; }
    box.innerHTML = "Ortografia: " + list.map(([a, b]) =>
      `<button data-from="${esc(a)}" data-to="${esc(b)}" title="trocar">${esc(a)} → <b>${esc(b)}</b></button>`).join("")
      + (list.length > 1 ? '<button data-all="1">corrigir todas</button>' : "");
    box.querySelectorAll("button").forEach((btn) => {
      btn.onclick = () => {
        if (btn.dataset.all) list.forEach(([a, b]) => replaceWord(a, b));
        else replaceWord(btn.dataset.from, btn.dataset.to);
        area.focus();
      };
    });
  };
  area.addEventListener("input", update);
  return update;
}
S.spellTr = attachSpell("d-tr", "d-spell");
S.spellNew = attachSpell("c-text", "c-spell");

/* ✨ Duas versões (informal e formal) de um balão, lendo as falas da página. */
$("d-versions").onclick = async () => {
  const u = currentUnit(); if (!u) return;
  const engine = $("d-vengine").value;
  if (engine === "gemini" && !(await confirmBox("Enviar o texto dos balões desta página para o Google (Gemini) para sugerir as versões?"))) return;
  const out = $("d-vout");
  out.classList.remove("hidden");
  out.innerHTML = `<span class="who">${engine === "gemini" ? "Gemini" : "modelo local"} lendo a página… (o modelo local pode levar até 1 minuto)</span>`;
  $("d-versions").disabled = true;
  const r = await call("suggest_versions", S.project, u.id, engine);
  $("d-versions").disabled = false;
  if (!r || S.unit !== u.id) { out.classList.add("hidden"); return; }
  out.innerHTML = `<span class="who">clique numa versão para usar (depois ajuste e salve) — ${esc(r.engine)}</span>
    <button data-v="informal"><b>Informal:</b> ${esc(r.informal)}</button>
    <button data-v="formal"><b>Formal:</b> ${esc(r.formal)}</button>`;
  out.querySelectorAll("button").forEach((b) => {
    b.onclick = () => {
      $("d-tr").value = r[b.dataset.v];
      $("d-tr").dispatchEvent(new Event("input", { bubbles: true }));
      $("d-tr").focus();
      toast("versão colocada na caixa; clique em Salvar tradução (ou Aplicar e renderizar)", "ok");
    };
  });
};
async function loadGemini() {
  const s = await call("gemini_status");
  if (!s) return;
  $("g-model").value = s.origin === "saved" && s.model !== "gemini-2.5-flash" ? s.model : "";
  $("g-status").textContent = s.configured
    ? `chave configurada (${s.origin === "env" ? "variável GEMINI_API_KEY" : "salva neste computador"}: ${s.hint}); modelo ${s.model}`
    : "sem chave: o Gemini fica desligado.";
}
$("g-save").onclick = async () => {
  const key = $("g-key").value.trim();
  if (!key) { toast("cole a chave da API", "bad"); return; }
  const s = await call("set_gemini", key, $("g-model").value.trim());
  if (s) { $("g-key").value = ""; toast("chave do Gemini salva neste computador", "ok"); loadGemini(); }
};
$("g-clear").onclick = async () => {
  const s = await call("set_gemini", "", "");
  if (s) { toast("chave apagada", "ok"); loadGemini(); }
};
