import { Helix, brandMark, icons, pill, toneOf } from "./art.js";

// ---------- helpers ----------

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const title = (s) => String(s).replace(/\b\w/g, (c) => c.toUpperCase());
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

async function api(path, body) {
  const res = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.detail || `${res.status} ${res.statusText}`);
  }
  return res.headers.get("content-type")?.includes("json") ? res.json() : res.blob();
}

function toast(text) {
  const t = Object.assign(document.createElement("div"), { className: "toast", textContent: text });
  $("#toasts").append(t);
  setTimeout(() => t.remove(), 2800);
}

function countUp(el, to, ms = 900) {
  if (reduceMotion) { el.textContent = to; return; }
  const start = performance.now();
  const step = (now) => {
    const k = Math.min(1, (now - start) / ms);
    el.textContent = Math.round(to * (1 - Math.pow(1 - k, 3)));
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function download(blob, name) {
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ---------- vocabulary ----------

const LABELS = {
  CHANGE_DRUG: "Change drug", ADJUST_DOSE: "Adjust dose", USE_DOSING_ALGORITHM: "Use dosing calculator",
  INDETERMINATE: "Not interpreted", NO_RECOMMENDATION: "No CPIC advice", STANDARD: "No change",
};
const ACTIONABLE = ["CHANGE_DRUG", "ADJUST_DOSE", "USE_DOSING_ALGORITHM"];
const STRENGTH = { Strong: 3, Moderate: 2, Optional: 1 };
const CONTEXTS = {
  clopidogrel: { "CVI ACS PCI": "Heart: ACS or stent", "CVI non-ACS non-PCI": "Heart: other", NVI: "Stroke or TIA" },
  phenytoin: { "PHT naive": "Starting now", "PHT use >3mos": "Taking over 3 months" },
  fosphenytoin: { "PHT naive": "Starting now", "PHT use >3mos": "Taking over 3 months" },
  carbamazepine: { "CBZ naive": "Starting now", "CBZ use >3mos": "Taking over 3 months", "CBZ-no alternatives": "No alternatives" },
  oxcarbazepine: { "OXC naive": "Starting now", "OXC use >3 mos": "Taking over 3 months" },
};
const ALERT_TEXT = {
  missing_test: (a) => `<b>${title(a.drug)}</b> has a gene guideline, but ${a.missing.join(", ")} wasn't tested.`,
  partial_test: (a) => `<b>${title(a.drug)}</b> advice uses partial results. Not tested: ${a.missing.join(", ")}.`,
  unknown_diplotype: (a) => `<b>${a.gene}</b> result ${esc(a.diplotype)} isn't in the CPIC tables, so it wasn't interpreted.`,
  needs_context: (a) => `<b>${title(a.drug)}</b> advice depends on why it's prescribed.`,
  no_match: (a) => `<b>${title(a.drug)}</b>: no CPIC recommendation matched these results.`,
};

const badge = (action) => `<span class="badge tone-${toneOf(action)}">${LABELS[action]}</span>`;
const strength = (s) => `<span class="strength" title="CPIC strength: ${esc(s || "not graded")}">${
  [1, 2, 3].map((i) => `<i class="${i <= (STRENGTH[s] || 0) ? "on" : ""}"></i>`).join("")}</span>`;

// ---------- state ----------

const state = { patient: null, review: null, health: null, report: null, chat: [], options: {} };

// ---------- shell ----------

function setupShell() {
  $("#brand").innerHTML = brandMark;
  $$(".nav button").forEach((b) => { $(".ico", b).innerHTML = icons[b.dataset.view]; b.addEventListener("click", () => go(b.dataset.view)); });
  $$("[data-goto]").forEach((b) => b.addEventListener("click", () => go(b.dataset.goto)));
  $(".ico-upload").outerHTML = icons.upload;
  $("#upload-close").innerHTML = icons.close;
  $("#drop-ico").innerHTML = icons.upload;
  $("#pdf").innerHTML = `${icons.download} Download PDF`;
  $("#json").innerHTML = `${icons.download} Download data`;
  paintThemeButton();
  $("#theme").addEventListener("click", toggleTheme);
  $("#switch").addEventListener("click", openSwitcher);
  $("#scrim").addEventListener("click", closeDrawer);
  addEventListener("keydown", (e) => { if (e.key === "Escape") { closeDrawer(); closeUpload(); closeSwitcher(); } });
  addEventListener("popstate", () => go(location.hash.slice(1) || "overview", false));
}

function go(view, push = true) {
  const btn = $(`.nav button[data-view="${view}"]`);
  if (!btn) return;
  $$(".nav button").forEach((b) => b.removeAttribute("aria-current"));
  btn.setAttribute("aria-current", "page");
  movePill(btn);
  $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));
  if (push) history.pushState(null, "", `${location.search}#${view}`);
  if (view === "report") loadReport();
  if (view === "ask") renderChat();
  if (view === "genes") requestAnimationFrame(animateSpectra);
  scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
}

function movePill(btn) {
  const nav = $(".nav"), pillEl = $(".nav .pill");
  const vertical = getComputedStyle(nav).flexDirection === "column";
  const offset = vertical ? btn.offsetTop - 8 : btn.offsetLeft - 8;
  pillEl.style.transform = vertical ? `translateY(${offset}px)` : `translateX(${offset}px)`;
}
addEventListener("resize", () => movePill($('.nav button[aria-current="page"]')));

function paintThemeButton() {
  const dark = document.documentElement.dataset.theme === "dark";
  $("#theme").innerHTML = dark ? icons.sun : icons.moon;
  $("#theme").setAttribute("aria-label", dark ? "Switch to light theme" : "Switch to dark theme");
}

function toggleTheme(e) {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  const apply = () => {
    document.documentElement.dataset.theme = next;
    localStorage.setItem("pgx-theme", next);
    paintThemeButton();
    renderGauge();
  };
  if (!document.startViewTransition || reduceMotion) return apply();
  const x = e.clientX, y = e.clientY;
  const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  document.startViewTransition(apply).ready.then(() => {
    document.documentElement.animate(
      { clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
      { duration: 650, easing: "cubic-bezier(.2,.8,.2,1)", pseudoElement: "::view-transition-new(root)" });
  });
}

// ---------- patient switcher ----------

let patientList = [];

function openSwitcher() {
  closeSwitcher();
  const btn = $("#switch"), r = btn.getBoundingClientRect();
  const pop = document.createElement("div");
  pop.className = "popover"; pop.id = "switcher";
  pop.style.left = `${r.left}px`; pop.style.top = `${r.bottom + scrollY + 8}px`;
  pop.innerHTML = `<input placeholder="Find a patient" aria-label="Find a patient"><ul role="listbox"></ul>`;
  document.body.append(pop);
  btn.setAttribute("aria-expanded", "true");
  const list = $("ul", pop), input = $("input", pop);
  const paint = (q = "") => {
    list.innerHTML = patientList.filter((p) => p.id.toLowerCase().includes(q.toLowerCase())).slice(0, 80)
      .map((p) => `<li><button role="option" data-id="${p.id}" aria-selected="${p.id === state.patient?.id}">
        <span>${p.id}</span><small>${p.age}, ${p.sex === "F" ? "female" : "male"}</small></button></li>`).join("");
  };
  paint();
  input.addEventListener("input", () => paint(input.value));
  list.addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-id]");
    if (!b) return;
    closeSwitcher();
    await loadPatient(b.dataset.id);
  });
  input.focus();
  setTimeout(() => addEventListener("click", outside), 0);
}
function outside(e) { if (!e.target.closest("#switcher, #switch")) closeSwitcher(); }
function closeSwitcher() {
  $("#switcher")?.remove();
  $("#switch").setAttribute("aria-expanded", "false");
  removeEventListener("click", outside);
}

async function loadPatient(id) {
  const p = await api(`/patients/${encodeURIComponent(id)}`);
  const url = new URL(location); url.searchParams.set("patient", id);
  history.replaceState(null, "", url);
  await setPatient(p);
}

async function setPatient(p) {
  state.patient = p; state.report = null; state.chat = [];
  state.review = await api("/review", p);
  renderAll();
}

// ---------- overview ----------

let helix;

function renderAll() {
  const p = state.patient, r = state.review;
  const sex = { F: "woman", M: "man" }[p.sex];
  $("#avatar").textContent = (p.id || "PT").replace(/^SYN-0*/, "").slice(0, 3);
  $("#pid").textContent = p.id || "Uploaded patient";
  $("#pmeta").textContent = [p.age && `${p.age} years`, p.sex && (p.sex === "F" ? "female" : "male")].filter(Boolean).join(", ");

  const meds = p.medications.length;
  const act = r.findings.filter((f) => ACTIONABLE.includes(f.action));
  $("#hero-who").textContent = p.id || "Uploaded patient";
  $("#hero-line").textContent = `${p.age ? `${p.age}-year-old ${sex || "patient"}` : "Patient"} taking ${meds} ${meds === 1 ? "medicine" : "medicines"}`;
  $("#hero-unit").innerHTML = act.length === 1 ? "medicine needs<br>a closer look" : "medicines need<br>a closer look";
  countUp($("#hero-count"), act.length);

  helix.setGenes(r.genes.filter((g) => g.kind !== "reported"));
  renderGlass(act);
  renderGauge();
  renderBars();
  renderAlerts();
  renderMeds();
  renderGenes();
  if ($("#view-ask").classList.contains("active")) renderChat();
  if ($("#view-report").classList.contains("active")) loadReport();
}

function renderGlass(act) {
  const gm = $("#glass-med"), gg = $("#glass-gene");
  gm.classList.remove("in"); gg.classList.remove("in");
  // replay the bars on each patient
  $$("#bars .fill").forEach((el) => { el.style.height = "0"; });
  const top = act[0];
  gm.innerHTML = top
    ? `<div class="label"><span>Most urgent</span>${badge(top.action)}</div><div class="value">${esc(title(top.drug))}</div>`
    : `<div class="label"><span>Medicines</span></div><div class="value">All clear</div>`;
  gm.onclick = () => top ? openMedicine(top) : go("medicines");
  gm.setAttribute("aria-label", top ? `Open ${top.drug}` : "Open medicines");

  const gene = state.review.genes.find((g) => g.effect === "change" || g.effect === "adjust") || state.review.genes[0];
  if (gene) {
    const [word, ...rest] = (gene.phenotype || "").split(" ");
    gg.innerHTML = `<div class="label"><span>${esc(gene.gene)}</span>${gene.activity_score ? `<span>AS ${esc(gene.activity_score)}</span>` : ""}</div>
      <div class="value">${esc(word)} <small>${esc(rest.join(" ").toLowerCase())}</small></div>`;
    gg.onclick = () => openGene(gene.gene);
    gg.hidden = false;
  } else gg.hidden = true;

  const gt = $("#glass-tested");
  gt.classList.remove("in");
  const genes = state.review.genes.filter((g) => g.kind !== "reported");
  const affecting = genes.filter((g) => g.effect === "change" || g.effect === "adjust").length;
  gt.innerHTML = `<div class="label"><span>Genes tested</span></div>
    <div class="value">${genes.length} <small>${affecting} ${affecting === 1 ? "affects" : "affect"} a medicine</small></div>
    <div class="dots">${genes.map((g) => `<i style="background:${g.effect === "none" ? "#D4D4D9" : `var(--${g.effect})`}" title="${esc(g.gene)}"></i>`).join("")}</div>`;
  gt.onclick = () => go("genes");
  gt.setAttribute("aria-label", "Open genes");

  [gm, gt, gg].forEach((el, i) => setTimeout(() => el.classList.add("in"), reduceMotion ? 0 : 1000 + i * 180));
}

function renderGauge() {
  if (!state.review) return;
  const f = state.review.findings;
  const counts = {
    change: f.filter((x) => x.action === "CHANGE_DRUG").length,
    adjust: f.filter((x) => ["ADJUST_DOSE", "USE_DOSING_ALGORITHM"].includes(x.action)).length,
    fine: f.filter((x) => !ACTIONABLE.includes(x.action)).length,
  };
  const total = f.length || 1;
  let start = 0;
  const arcs = ["change", "adjust", "fine"].map((k) => {
    const len = (counts[k] / total) * 100;
    const seg = `<path d="M20 110 A90 90 0 0 1 200 110" pathLength="100" fill="none" stroke="var(--${k})" stroke-width="16" stroke-linecap="round"
      stroke-dasharray="0 100" data-len="${Math.max(0, len - 1.5)}" data-off="${-start}" stroke-dashoffset="${-start}"/>`;
    start += len;
    return counts[k] ? seg : "";
  }).join("");
  $("#gauge").innerHTML = `
    <svg viewBox="0 0 220 130" aria-hidden="true">
      <path d="M20 110 A90 90 0 0 1 200 110" fill="none" stroke="var(--surface)" stroke-width="16" stroke-linecap="round"/>
      ${arcs}
    </svg>
    <div class="center"><b>${f.length}</b><small>${f.length === 1 ? "medicine" : "medicines"}</small></div>
    <div class="legend">
      <span><i style="background:var(--change)"></i>${counts.change} change</span>
      <span><i style="background:var(--adjust)"></i>${counts.adjust} adjust</span>
      <span><i style="background:var(--fine)"></i>${counts.fine} no change</span>
    </div>`;
  requestAnimationFrame(() => $$("#gauge path[data-len]").forEach((p, i) => {
    p.style.transition = `stroke-dasharray 1.1s cubic-bezier(.2,.8,.2,1) ${0.25 + i * 0.12}s`;
    p.setAttribute("stroke-dasharray", `${p.dataset.len} 100`);
  }));
}

const LEVEL = { metabolizer: [10, 30, 50, 75, 95], function: [10, 30, 50, 75] };

function renderBars() {
  const genes = state.review.genes.filter((g) => g.scale);
  $("#bars").innerHTML = genes.map((g) => `
    <div class="bar" title="${esc(g.gene)}: ${esc(g.phenotype)}">
      <div class="track"><div class="fill" data-h="${LEVEL[g.scale][g.position]}"
        style="background:linear-gradient(180deg, var(--${g.effect === "none" ? "ink-2" : g.effect}), color-mix(in srgb, var(--${g.effect === "none" ? "ink-2" : g.effect}) 45%, transparent))"></div></div>
      <span class="name">${esc(g.gene)}</span>
    </div>`).join("") || `<p class="empty-note">No genes with a function scale were tested.</p>`;
  requestAnimationFrame(() => $$("#bars .fill").forEach((el, i) => {
    el.style.transitionDelay = `${0.2 + i * 0.06}s`;
    el.style.height = `${el.dataset.h}%`;
  }));
}

function renderAlerts() {
  const alerts = state.review.alerts;
  $("#alerts-card").hidden = !alerts.length;
  $("#alerts").innerHTML = alerts.map((a) => `
    <div class="alert"><span class="ico">${icons.alert}</span><span>${ALERT_TEXT[a.type](a)}</span></div>`).join("");
}

// ---------- medicines ----------

function medCard(f) {
  const genes = Object.entries(f.matched_on).filter(([, v]) => !["No Result", "Any Result"].includes(v)).map(([g]) => g);
  return `<button class="med" data-drug="${esc(f.drug)}" data-pop="${esc(f.population)}">
    <span class="art">${pill(f.action, 52)}</span>
    <span>
      <h4>${esc(f.drug)}</h4>
      ${badge(f.action)} ${strength(f.strength)}
      <p>${esc(f.recommendation)}</p>
      <span class="genes">${genes.map((g) => `<span class="chip">${esc(g)}</span>`).join("")}</span>
    </span>
  </button>`;
}

function renderMeds() {
  const r = state.review;
  const top = r.findings.slice(0, 3);
  $("#meds-top").innerHTML = top.map(medCard).join("") || `<p class="empty-note">None of these medicines has a gene guideline.</p>`;
  $("#meds-all").innerHTML = r.findings.map(medCard).join("");
  $("#no-guideline").textContent = r.no_guideline.length
    ? `No gene guideline for: ${r.no_guideline.join(", ")}.` : "";
  $$(".med").forEach((b) => b.addEventListener("click", () => {
    openMedicine(r.findings.find((f) => f.drug === b.dataset.drug && f.population === b.dataset.pop));
  }));
}

// ---------- genes ----------

const fnClass = (fn = "") => /no function/i.test(fn) ? "f-no" : /decreased/i.test(fn) ? "f-dec" : /increased/i.test(fn) ? "f-inc" : "";

function renderGenes() {
  $("#genes").innerHTML = state.review.genes.map((g) => {
    const head = `<div class="gene-top"><div><div class="gene-name">${esc(g.gene)}</div>
      ${g.effect !== "none" ? `<span class="badge tone-${g.effect}">${{ change: "Changes a medicine", adjust: "Adjusts a dose", fine: "No change needed" }[g.effect]}</span>` : `<span class="chip">No current medicine affected</span>`}
      </div>${g.activity_score ? `<div class="score"><b>${esc(g.activity_score)}</b><small>activity score</small></div>` : ""}</div>`;
    let body = "";
    if (g.kind === "hla") {
      body = `<div class="alleles">${g.result.split(", ").map((x) => `<span class="allele ${/positive/.test(x) ? "f-no" : ""}">${esc(x)}</span>`).join("")}</div>`;
    } else if (g.kind === "reported") {
      body = `<p class="phenotype">${esc(g.diplotype)}. Reported for dosing calculators; CPIC has no phenotype table for this gene.</p>`;
    } else {
      body = `<div class="alleles">${g.alleles.map((a) => `<span class="allele ${fnClass(a.function)}">${esc(a.name)}<small>${esc(a.function || "unknown")}</small></span>`).join("")}</div>
        <p class="phenotype">${esc(g.phenotype)}</p>
        ${g.scale ? `<div class="spectrum ${g.scale}"><div class="rail-line"><span class="marker" data-pos="${(g.position / (g.steps.length - 1)) * 100}"></span></div>
          <div class="steps">${g.steps.map((s, i) => `<span class="${i === g.position ? "on" : ""}">${s}</span>`).join("")}</div></div>` : ""}`;
    }
    const drugs = g.drugs.length ? `<div class="drugs">${g.drugs.map((d) =>
      `<button class="badge tone-${toneOf(d.action)}" data-drug="${esc(d.drug)}">${esc(title(d.drug))}</button>`).join("")}</div>` : "";
    return `<article class="card gene" id="gene-${esc(g.gene)}">${head}${body}${drugs}</article>`;
  }).join("");
  $$("#genes .drugs button").forEach((b) => b.addEventListener("click", () =>
    openMedicine(state.review.findings.find((f) => f.drug === b.dataset.drug))));
  if ($("#view-genes").classList.contains("active")) requestAnimationFrame(animateSpectra);
}

function animateSpectra() {
  $$(".spectrum .marker").forEach((m, i) => {
    m.style.left = "0%";
    setTimeout(() => { m.style.transitionDelay = `${i * 0.05}s`; m.style.left = `${m.dataset.pos}%`; }, 60);
  });
}

function openGene(gene) {
  go("genes");
  setTimeout(() => {
    const el = $(`#gene-${CSS.escape(gene)}`);
    if (!el) return;
    el.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
    el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 1600);
  }, 120);
}

// ---------- medicine drawer + what-if ----------

let lastFocus = null;

async function openMedicine(f) {
  if (!f) return;
  lastFocus = document.activeElement;
  const d = $("#drawer");
  const src = f.source, cite = src.citations?.[0] || {};
  const pheno = Object.entries(f.matched_on).filter(([, v]) => !["No Result", "Any Result"].includes(v));
  const editable = pheno.map(([g]) => g).filter((g) => state.patient.genotype[g]);
  const contexts = CONTEXTS[f.drug];

  d.innerHTML = `
    <div class="drawer-head">
      <div>
        <div class="hero-pill">${pill(f.action, 120)}</div>
        <h2 id="drawer-title">${esc(f.drug)}</h2>
        <div style="margin-top:10px">${badge(f.action)} ${strength(f.strength)} <span class="sub" style="display:inline">${esc(f.strength || "")} evidence</span></div>
      </div>
      <button class="icon-btn" id="drawer-close" aria-label="Close">${icons.close}</button>
    </div>

    <section><h3>What CPIC recommends</h3><p class="rec">${esc(f.recommendation)}</p></section>

    ${f.implications.length ? `<section><h3>Why</h3><ul>${f.implications.map((i) => `<li>${esc(i)}</li>`).join("")}</ul></section>` : ""}

    <section><h3>Based on</h3><div class="basis">${pheno.map(([g, v]) => {
      const card = state.review.genes.find((x) => x.gene === g);
      return `<span><b>${esc(g)}</b> ${esc(card?.diplotype || "")} ${esc(card?.phenotype || v)}</span>`;
    }).join("")}${f.population !== "general" ? `<span>Context: ${esc(contexts?.[f.population] || f.population)}</span>` : ""}</div></section>

    ${editable.length || contexts ? `
    <section class="whatif" aria-live="polite">
      <h3 style="margin-top:0">What if the result were different?</h3>
      <div class="row">
        ${editable.map((g) => `<div><label for="wi-${g}">${esc(g)}</label><select class="select" id="wi-${g}" data-gene="${g}"><option>Loading…</option></select></div>`).join("")}
        ${contexts ? `<div><label for="wi-ctx">Prescribed for</label><select class="select" id="wi-ctx">${Object.entries(contexts).map(([k, v]) =>
          `<option value="${esc(k)}" ${k === f.population ? "selected" : ""}>${esc(v)}</option>`).join("")}</select></div>` : ""}
      </div>
      <div class="compare">
        <div class="side-card"><span class="sub">This patient</span><div style="margin-top:6px">${badge(f.action)}</div><p>${esc(f.recommendation)}</p></div>
        <div class="arrow">${icons.swap}</div>
        <div class="side-card" id="wi-result"><span class="sub">Pick a different result to compare</span></div>
      </div>
    </section>` : ""}

    <section><h3>Source</h3><div class="source">
      ${src.url ? `<a href="${esc(src.url)}" target="_blank" rel="noopener">${esc(src.name)}</a>` : `<span>${esc(src.name)}</span>`}
      ${cite.pmid ? `<span>${esc(cite.title || "")} ${cite.year ? `(${cite.year})` : ""}. <a href="https://pubmed.ncbi.nlm.nih.gov/${esc(cite.pmid)}/" target="_blank" rel="noopener">PMID ${esc(cite.pmid)}</a></span>` : ""}
      <span class="sub">CPIC data ${esc(state.review.data_version)}. Decision support for clinician review.</span>
    </div></section>`;

  $("#scrim").classList.add("open");
  d.classList.add("open");
  $("#drawer-close").addEventListener("click", closeDrawer);
  $("#drawer-close").focus();

  for (const g of editable) {
    const sel = $(`#wi-${CSS.escape(g)}`);
    const opts = state.options[g] ||= await api(`/genes/${encodeURIComponent(g)}/options`);
    const current = state.patient.genotype[g];
    const list = opts.some((o) => o.diplotype === current) ? opts : [{ diplotype: current, phenotype: "" }, ...opts];
    sel.innerHTML = list.map((o) => `<option value="${esc(o.diplotype)}" ${o.diplotype === current ? "selected" : ""}>${esc(o.diplotype)}${o.phenotype ? ` (${esc(o.phenotype.replace(" Metabolizer", "").replace(" Function", ""))})` : ""}</option>`).join("");
    sel.addEventListener("change", () => whatIf(f, editable));
  }
  $("#wi-ctx")?.addEventListener("change", () => whatIf(f, editable));
}

async function whatIf(f, genes) {
  const genotype = { ...state.patient.genotype };
  genes.forEach((g) => { genotype[g] = $(`#wi-${CSS.escape(g)}`).value; });
  const indication = $("#wi-ctx")?.value ?? state.patient.medications.find((m) => m.name === f.drug)?.indication;
  const box = $("#wi-result");
  box.innerHTML = `<div class="skeleton" style="width:40%"></div><div class="skeleton"></div><div class="skeleton" style="width:80%"></div>`;
  try {
    const r = await api("/whatif", { drug: f.drug, genotype, indication, age: state.patient.age });
    const rec = r.recommendations.find((x) => x.population === (indication || "general")) || r.recommendations[0];
    const changed = genes.filter((g) => genotype[g] !== state.patient.genotype[g]).map((g) => `${g} ${genotype[g]}`);
    box.innerHTML = rec
      ? `<span class="sub">If ${esc(changed.join(", ") || "the context changed")}</span><div style="margin-top:6px">${badge(rec.action)}</div><p>${esc(rec.text)}</p>`
      : `<span class="sub">No CPIC recommendation matches that result.</span>`;
  } catch (e) {
    box.innerHTML = `<span class="error">${esc(e.message)}</span>`;
  }
  box.classList.remove("swap"); void box.offsetWidth; box.classList.add("swap");
}

function closeDrawer() {
  if (!$("#drawer").classList.contains("open")) return;
  $("#drawer").classList.remove("open");
  $("#scrim").classList.remove("open");
  lastFocus?.focus();
}

// ---------- report ----------

function markdown(md) {
  const inline = (s) => esc(s)
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
    .replace(/(^|[^*])\*(.+?)\*/g, "$1<i>$2</i>")
    .replace(/\[(\d+)\]/g, '<span class="cite">[$1]</span>')
    .replace(/(https?:\/\/[^\s)]+)/g, '<a href="$1" target="_blank" rel="noopener">source</a>');
  let html = "", list = false;
  for (const raw of md.split("\n")) {
    const line = raw.trimEnd();
    if (/^\s*-\s/.test(line)) { if (!list) { html += "<ul>"; list = true; } html += `<li>${inline(line.replace(/^\s*-\s/, ""))}</li>`; continue; }
    if (/^\s{2,}\S/.test(raw) && list) { html = html.replace(/<\/li>$/, `<br>${inline(line.trim())}</li>`); continue; }
    if (list) { html += "</ul>"; list = false; }
    if (line.startsWith("### ")) html += `<h3>${inline(line.slice(4))}</h3>`;
    else if (/^\*.*\*$/.test(line)) html += `<p class="fine">${inline(line.slice(1, -1))}</p>`;
    else if (line) html += `<p>${inline(line)}</p>`;
  }
  return html + (list ? "</ul>" : "");
}

async function loadReport() {
  if (!state.patient) return;
  const doc = $("#doc");
  if (!state.report) {
    doc.innerHTML = [40, 100, 90, 70, 100, 60].map((w) => `<div class="skeleton" style="width:${w}%"></div>`).join("");
    const useLlm = !!state.health?.llm_available;
    state.report = await api(`/report?use_llm=${useLlm}`, state.patient);
  }
  const r = state.report;
  doc.innerHTML = markdown(r.narrative);
  const byModel = r.generated_by === "llm";
  $("#report-meta").innerHTML = `
    <h3>How this was written</h3>
    <div class="verified" style="margin-top:12px"><i>${icons.check}</i>
      <span>${byModel ? `Written by ${esc(state.health.llm)} and checked against the CPIC sources` : "Recommendations quoted directly from CPIC"}</span></div>
    ${r.issues.length ? `<p class="sub" style="margin-top:12px">The model's draft was set aside because:</p><ul class="sub">${r.issues.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>` : ""}
    <p class="sub" style="margin-top:12px">CPIC data ${esc(r.analysis.data_version)}</p>`;
  $("#pdf").onclick = async () => { download(await api("/report.pdf", state.patient), `pgx_${state.patient.id || "report"}.pdf`); toast("PDF downloaded"); };
  $("#json").onclick = () => { download(new Blob([JSON.stringify(r.analysis, null, 2)], { type: "application/json" }), `pgx_${state.patient.id || "report"}.json`); toast("Data downloaded"); };
}

// ---------- chat ----------

function suggestions() {
  const f = state.review.findings;
  const act = f.find((x) => x.action === "CHANGE_DRUG") || f.find((x) => ACTIONABLE.includes(x.action));
  const gene = act && Object.keys(act.matched_on).find((g) => state.patient.genotype[g]);
  const s = [];
  if (act) s.push(`Why is ${act.drug} flagged?`, `What are the alternatives to ${act.drug}?`);
  if (gene) s.push(`What if ${gene} were normal?`);
  s.push("Which tests are missing?");
  return s;
}

function renderChat() {
  const box = $("#chat");
  if (!state.health?.llm_available) {
    box.innerHTML = `<div class="offline card">
      <div style="width:120px;height:120px">${pill("STANDARD", 120)}</div>
      <h2>Chat isn't switched on in this version</h2>
      <p>Chat answers questions about a patient using the same CPIC tools as the review, through a language model. This deployment runs without one.</p>
      <p>Everything else, including the review, what-if, genes and the PDF report, works as normal.</p></div>`;
    return;
  }
  box.innerHTML = `<div class="messages" id="messages"></div>
    <div><div class="suggestions" id="suggest"></div>
    <form class="composer" id="composer"><input id="q" placeholder="Ask about this patient's medicines" aria-label="Question" autocomplete="off">
    <button class="btn primary" aria-label="Send">${icons.send}</button></form></div>`;
  paintMessages();
  $("#suggest").innerHTML = suggestions().map((s) => `<button type="button">${esc(s)}</button>`).join("");
  $$("#suggest button").forEach((b) => b.addEventListener("click", () => ask(b.textContent)));
  $("#composer").addEventListener("submit", (e) => { e.preventDefault(); const q = $("#q").value.trim(); if (q) ask(q); });
}

function paintMessages(thinking = false) {
  const box = $("#messages");
  if (!box) return;
  box.innerHTML = state.chat.map((m) => m.role === "user"
    ? `<div class="msg user">${esc(m.content)}</div>`
    : `<div class="msg bot ${m.issues?.length ? "warn" : ""}">${esc(m.content).replace(/\n/g, "<br>")}
        ${m.issues?.length ? `<p class="sub" style="margin:8px 0 0">Not fully supported by the sources: ${esc(m.issues.join("; "))}</p>` : ""}
        ${m.trace?.length ? `<details class="tools"><summary>${m.trace.length} tool ${m.trace.length === 1 ? "call" : "calls"}</summary>
          ${m.trace.map((t) => `<pre>${esc(t.tool)}(${esc(JSON.stringify(t.args))})\n\n${esc(JSON.stringify(t.result, null, 2))}</pre>`).join("")}</details>` : ""}
      </div>`).join("") + (thinking ? `<div class="msg bot"><span class="typing"><i></i><i></i><i></i></span></div>` : "");
  box.scrollTop = box.scrollHeight;
}

async function ask(q) {
  $("#q").value = "";
  const history = state.chat.map(({ role, content }) => ({ role, content }));
  state.chat.push({ role: "user", content: q });
  paintMessages(true);
  try {
    const r = await api("/chat", { patient: state.patient, question: q, history });
    state.chat.push({ role: "assistant", content: r.answer, trace: r.trace, issues: r.issues });
  } catch (e) {
    state.chat.push({ role: "assistant", content: `The model didn't answer: ${e.message}` });
  }
  paintMessages();
}

// ---------- upload ----------

let uploaded = null, medNames = [];

function openUpload() {
  uploaded = null; medNames = [];
  $("#upload-details").hidden = true; $("#upload-error").hidden = true;
  $("#upload-go").disabled = true;
  $("#drop-title").textContent = "Drop a file here or choose one";
  $("#drop-sub").textContent = "Read by your local server only";
  paintChips();
  $("#upload").classList.add("open");
  $("#scrim").classList.add("open");
}
function closeUpload() {
  if (!$("#upload").classList.contains("open")) return;
  $("#upload").classList.remove("open");
  if (!$("#drawer").classList.contains("open")) $("#scrim").classList.remove("open");
}

async function readFile(file) {
  $("#upload-error").hidden = true;
  try {
    const parsed = await api("/upload", { filename: file.name, content: await file.text() });
    uploaded = { ...parsed, id: parsed.id || file.name.split(".")[0] };
    medNames = parsed.medications.map((m) => m.name);
    $("#drop-title").textContent = file.name;
    $("#drop-sub").textContent = `${Object.keys(parsed.genotype).length} gene results, ${medNames.length} medicines found`;
    $("#age").value = parsed.age ?? "";
    $("#upload-details").hidden = false;
    $("#upload-go").disabled = false;
    paintChips();
    $("#med-entry").focus();
  } catch (e) {
    $("#upload-error").textContent = e.message;
    $("#upload-error").hidden = false;
  }
}

function paintChips() {
  $$("#med-chips .chip").forEach((c) => c.remove());
  medNames.forEach((m) => $("#med-entry").insertAdjacentHTML("beforebegin",
    `<span class="chip">${esc(m)}<button type="button" aria-label="Remove ${esc(m)}" data-m="${esc(m)}">${icons.close}</button></span>`));
  $$("#med-chips .chip button").forEach((b) => b.addEventListener("click", () => { medNames = medNames.filter((x) => x !== b.dataset.m); paintChips(); }));
}

function setupUpload(drugs) {
  $("#drug-list").innerHTML = drugs.map((d) => `<option value="${esc(d)}">`).join("");
  $("#upload-open").addEventListener("click", openUpload);
  $("#upload-close").addEventListener("click", closeUpload);
  $("#upload-cancel").addEventListener("click", closeUpload);
  $("#file").addEventListener("change", (e) => e.target.files[0] && readFile(e.target.files[0]));
  const drop = $("#drop");
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => e.dataTransfer.files[0] && readFile(e.dataTransfer.files[0]));
  $("#med-entry").addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      const v = e.target.value.trim().toLowerCase();
      if (v && !medNames.includes(v)) medNames.push(v);
      e.target.value = ""; paintChips();
    }
  });
  $("#upload-go").addEventListener("click", async () => {
    const pending = $("#med-entry").value.trim().toLowerCase();
    if (pending && !medNames.includes(pending)) medNames.push(pending);
    const old = Object.fromEntries((uploaded.medications || []).map((m) => [m.name, m.indication]));
    const patient = { ...uploaded, age: Number($("#age").value) || null,
      medications: medNames.map((n) => ({ name: n, indication: old[n] ?? (CONTEXTS[n] ? Object.keys(CONTEXTS[n])[0] : null) })) };
    closeUpload();
    const url = new URL(location); url.searchParams.delete("patient"); history.replaceState(null, "", url);
    await setPatient(patient);
    go("overview");
    toast(`Reviewed ${patient.id}`);
  });
}

// ---------- helix interaction ----------

function setupHelix() {
  const tip = $("#bead-tip"), host = $("#helix"), hero = $(".hero");
  helix = new Helix(host, {
    onHover(gene, x, y) {
      if (!gene) return tip.classList.remove("show");
      const hr = host.getBoundingClientRect(), pr = hero.getBoundingClientRect();
      tip.style.left = `${hr.left - pr.left + x}px`; tip.style.top = `${hr.top - pr.top + y}px`;
      tip.textContent = `${gene.gene}: ${gene.phenotype}`;
      tip.classList.add("show");
    },
    onSelect: (gene) => openGene(gene.gene),
  });
}

// ---------- start ----------

async function start() {
  setupShell();
  setupHelix();
  const [health, list, drugs] = await Promise.all([api("/health"), api("/patients"), api("/drugs")]);
  state.health = health; patientList = list;
  const status = $("#status");
  status.classList.toggle("on", health.llm_available);
  $("span", status).textContent = health.llm_available ? `${health.llm} connected` : "No language model";
  setupUpload(drugs);
  const id = new URLSearchParams(location.search).get("patient") || "SYN-0108";
  await loadPatient(list.some((p) => p.id === id) ? id : list[0].id);
  const view = location.hash.slice(1);
  go(view && $(`#view-${view}`) ? view : "overview", false);
}

start().catch((e) => {
  document.body.insertAdjacentHTML("beforeend", `<div class="toasts"><div class="toast">Couldn't load: ${esc(e.message)}</div></div>`);
});
