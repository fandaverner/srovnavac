/* Hlídač cen – statický frontend. Data čte z data/*.json, sledování přidává
 * přes předvyplněné GitHub issue, které zpracuje workflow v repozitáři. */
"use strict";

const state = { index: null, alerts: [], shown: 48, chart: null };
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const fmtCzk = (n) =>
  n == null ? "–" : new Intl.NumberFormat("cs-CZ", { maximumFractionDigits: 0 }).format(n) + " Kč";
const fmtDate = (iso) =>
  new Date(iso + (iso.length === 10 ? "T12:00:00" : "")).toLocaleDateString("cs-CZ", { day: "numeric", month: "numeric", year: "numeric" });
const fmtPct = (n) => (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(n).toLocaleString("cs-CZ", { maximumFractionDigits: 1 }) + " %";
const TYPE_LABEL = { category: "Kategorie", product: "Produkt", model: "Model" };

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

function img(src, alt = "") {
  const i = el("img", { src: src || "", alt, loading: "lazy", referrerpolicy: "no-referrer" });
  i.addEventListener("error", () => { i.style.visibility = "hidden"; });
  return i;
}

/* Stejná normalizace jako v Pythonu (collector/watches.py), aby náhled modelu sedel. */
function normalize(text) {
  return text.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "")
    .replace(/(\d)\s*(gb|tb)\b/g, "$1$2").replace(/[^a-z0-9]+/g, " ").trim();
}
function matchesModel(watch, name, price) {
  const words = ` ${normalize(name)} `;
  const toks = (v) => (v ? normalize(Array.isArray(v) ? v.join(" ") : v).split(" ").filter(Boolean) : []);
  if (toks(watch.keywords).some((t) => !words.includes(` ${t} `))) return false;
  if (toks(watch.exclude).some((t) => words.includes(` ${t} `))) return false;
  if (watch.max_price && price > +watch.max_price) return false;
  return true;
}

/* ------------------------------------------------------------ načtení */

async function load() {
  const get = (p) => fetch(p, { cache: "no-cache" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const [index, alerts] = await Promise.all([get("data/index.json"), get("data/alerts.json")]);
  state.index = index || { products: [], watches: [], status: [] };
  state.alerts = alerts || [];
  render();
}

function repoSlug() {
  if (state.index?.repo) return state.index.repo;
  const m = location.hostname.match(/^([^.]+)\.github\.io$/);
  const path = location.pathname.split("/").filter(Boolean)[0];
  return m && path ? `${m[1]}/${path}` : "fandaverner/srovnavac";
}

function render() {
  const { index } = state;
  $("#updated").textContent = index.generated_at
    ? `Aktualizováno ${new Date(index.generated_at).toLocaleString("cs-CZ", { dateStyle: "medium", timeStyle: "short" })}`
    : "Zatím neproběhl žádný sběr dat";
  renderStatus();
  renderDeals();
  renderWatches();
  renderFilters();
  renderProducts();
}

function renderStatus() {
  const failed = (state.index.status || []).filter((s) => !s.ok);
  const banner = $("#status-banner");
  banner.hidden = !failed.length;
  banner.replaceChildren();
  if (!failed.length) return;
  const names = Object.fromEntries((state.index.watches || []).map((w) => [w.id, w.name]));
  banner.append(
    el("b", {}, `Při posledním sběru se nepodařilo načíst ${failed.length} ${failed.length === 1 ? "zdroj" : "zdroje"}:`),
    el("ul", {}, failed.map((s) => el("li", {}, `${names[s.watch] || s.url}: ${s.error}`))),
    state.index.runner === "github-hosted"
      ? el("p", {}, "Velké obchody blokují servery GitHubu. Nastav sběr na vlastním počítači podle ",
          el("a", { href: `https://github.com/${repoSlug()}#sb%C4%9Br-z-vlastn%C3%ADho-po%C4%8D%C3%ADta%C4%8De`, target: "_blank", rel: "noopener" }, "návodu"), ".")
      : null
  );
}

/* ------------------------------------------------------------ slevy */

function dealCard(a) {
  const card = el("button", { class: "card deal", type: "button", onclick: () => openProduct(a.product_id || a.id) },
    el("div", { class: "img" }, img(a.image, a.name), el("span", { class: "pill" }, `−${Math.round(a.drop_pct)} %`)),
    el("div", { class: "body" },
      el("div", { class: "shop" }, a.shop),
      el("div", { class: "name", title: a.name }, a.name),
      el("div", { class: "price" }, fmtCzk(a.price), el("span", { class: "was" }, fmtCzk(a.baseline))),
      el("div", {},
        a.all_time_low ? el("span", { class: "badge deal" }, "Historické minimum") : null, " ",
        a.low_confidence ? el("span", { class: "badge plain" }, "Krátká historie") : null),
      el("div", { class: "reason" }, a.reason)
    )
  );
  return card;
}

function renderDeals() {
  const today = state.index.date;
  const todays = state.alerts.filter((a) => a.date === today);
  // aktivní anomálie (i ty, na které už se upozorňovalo dříve a cena stále drží)
  const known = new Set(todays.map((a) => a.product_id));
  const active = state.index.products
    .filter((p) => p.anomaly && !known.has(p.id))
    .map((p) => ({ ...p, product_id: p.id, ...p.anomaly, all_time_low: p.is_all_time_low }));
  const all = [...todays, ...active].sort((a, b) => b.drop_pct - a.drop_pct);
  $("#deals-count").textContent = all.length || "";
  const box = $("#deals-today");
  box.replaceChildren();
  if (!all.length) {
    box.append(
      state.index.products.length
        ? el("div", { class: "empty" }, el("p", {}, el("b", {}, "Dnes žádná neobvyklá sleva.")),
            el("p", { class: "muted" }, `Hlídám ${state.index.products.length} produktů. Jakmile něco nezvykle zlevní, objeví se to tady.`))
        : $("#empty-tpl").content.cloneNode(true)
    );
  } else {
    all.forEach((a) => box.append(dealCard(a)));
  }

  const limit = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10);
  const older = state.alerts.filter((a) => a.date !== today && a.date >= limit);
  const list = $("#deals-history");
  list.replaceChildren();
  if (!older.length) list.append(el("p", { class: "muted" }, "Zatím nic."));
  older.forEach((a) =>
    list.append(
      el("div", { class: "row-item" }, img(a.image),
        el("div", { class: "grow" },
          el("div", { class: "title" }, a.name),
          el("div", { class: "sub" }, `${fmtDate(a.date)} · ${a.shop} · ${fmtCzk(a.price)} (−${Math.round(a.drop_pct)} %)`)),
        el("div", { class: "row-actions" },
          el("button", { class: "btn small", onclick: () => openProduct(a.product_id) }, "Historie"),
          el("a", { class: "btn small", href: a.url, target: "_blank", rel: "noopener" }, "Do obchodu")))
    )
  );
}

/* ------------------------------------------------------------ sledování */

function productsOf(watchId) {
  return state.index.products.filter((p) => p.watches.includes(watchId) && !p.stale);
}

function renderWatches() {
  const watches = state.index.watches || [];
  $("#watches-count").textContent = watches.length || "";
  const status = Object.fromEntries((state.index.status || []).map((s) => [s.watch, s]));
  const list = $("#watch-list");
  list.replaceChildren();
  if (!watches.length) list.append(el("p", { class: "muted" }, "Zatím nic nesledujete."));
  for (const w of watches) {
    const items = productsOf(w.id).sort((a, b) => a.price - b.price);
    const cheapest = items[0];
    const st = status[w.id];
    const detail = w.type === "model"
      ? `„${w.keywords}“${w.exclude ? ` bez „${w.exclude}“` : ""}${w.max_price ? ` do ${fmtCzk(w.max_price)}` : ""}`
      : w.url;
    list.append(
      el("div", { class: "row-item" },
        cheapest ? img(cheapest.image) : el("div", { style: "width:48px" }),
        el("div", { class: "grow" },
          el("div", { class: "title" }, el("span", { class: "badge" }, TYPE_LABEL[w.type]), " ", w.name),
          el("div", { class: "sub" }, detail),
          el("div", { class: "sub" },
            items.length
              ? `${items.length} ${items.length === 1 ? "produkt" : items.length < 5 ? "produkty" : "produktů"}, nejlevněji ${fmtCzk(cheapest.price)} (${cheapest.shop})`
              : st && !st.ok ? `⚠️ ${st.error}` : "Zatím bez dat – počkejte na nejbližší sběr.")),
        el("div", { class: "row-actions" },
          items.length ? el("button", { class: "btn small", onclick: () => openWatch(w) }, "Historie cen") : null,
          items.length ? el("button", { class: "btn small", onclick: () => { $("#f-watch").value = w.id; switchTab("products"); renderProducts(); } }, "Produkty") : null,
          el("button", { class: "btn small danger", onclick: () => removeWatch(w) }, "Zrušit")))
    );
  }
}

function openIssue(title, payload, note) {
  const body = `${note}\n\n\`\`\`json\n${JSON.stringify(payload, null, 2)}\n\`\`\`\n`;
  const url = `https://github.com/${repoSlug()}/issues/new?` +
    new URLSearchParams({ title, body, labels: "sledovani" }).toString();
  window.open(url, "_blank", "noopener");
}

function removeWatch(w) {
  openIssue(`[sledování] Zrušit: ${w.name}`, { action: "remove", id: w.id },
    "Požadavek na zrušení sledování z webu Hlídač cen. Po odeslání ho automaticky zpracuje GitHub Actions.");
}

function setupForm() {
  const form = $("#watch-form");
  const sync = () => {
    const type = form.type.value;
    $$("[data-for]", form).forEach((n) => { n.hidden = !n.dataset.for.split(" ").includes(type); });
    form.url.required = type !== "model";
    form.keywords.required = type === "model";
    updatePreview();
  };
  const updatePreview = () => {
    const box = $("#model-preview");
    const kw = form.keywords.value.trim();
    if (form.type.value !== "model" || !kw || !state.index) { box.textContent = ""; return; }
    const w = { keywords: kw, exclude: form.exclude.value, max_price: form.max_price.value };
    const hits = state.index.products.filter((p) => !p.stale && matchesModel(w, p.name, p.price)).sort((a, b) => a.price - b.price);
    box.textContent = hits.length
      ? `V aktuálních datech odpovídá ${hits.length} produktů, nejlevněji ${fmtCzk(hits[0].price)}: ${hits[0].name} (${hits[0].shop}).`
      : "V aktuálně sledovaných kategoriích zatím nic neodpovídá. Přidejte i kategorii, kde se model prodává.";
  };
  form.addEventListener("change", sync);
  form.addEventListener("input", updatePreview);
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(form));
    const type = f.type;
    const payload = { action: "add", type };
    if (type === "model") {
      payload.keywords = f.keywords.trim();
      if (f.exclude.trim()) payload.exclude = f.exclude.trim();
    } else {
      payload.url = f.url.trim();
    }
    if (type === "category" && f.pages) payload.pages = Math.min(10, Math.max(1, parseInt(f.pages, 10) || 3));
    if (type !== "product" && f.max_price) payload.max_price = Number(f.max_price);
    if (f.min_drop_pct) payload.min_drop_pct = Number(f.min_drop_pct);
    payload.name = f.name.trim() || payload.keywords || payload.url;
    openIssue(`[sledování] Přidat: ${payload.name}`, payload,
      "Požadavek na nové sledování z webu Hlídač cen. Po odeslání ho automaticky zpracuje GitHub Actions.");
  });
  sync();
}

/* ------------------------------------------------------------ produkty */

function renderFilters() {
  const sel = $("#f-watch");
  const current = sel.value;
  sel.replaceChildren(el("option", { value: "" }, "Všechna sledování"),
    ...(state.index.watches || []).map((w) => el("option", { value: w.id }, `${TYPE_LABEL[w.type]}: ${w.name}`)));
  sel.value = current;
}

function productCard(p) {
  const chg = p.change_pct || 0;
  return el("button", { class: "card" + (p.anomaly ? " deal" : ""), type: "button", onclick: () => openProduct(p.id) },
    el("div", { class: "img" }, img(p.image, p.name), p.anomaly ? el("span", { class: "pill" }, `−${Math.round(p.anomaly.drop_pct)} %`) : null),
    el("div", { class: "body" },
      el("div", { class: "shop" }, p.shop, p.stale ? " · neaktuální" : ""),
      el("div", { class: "name", title: p.name }, p.name),
      el("div", { class: "price" }, fmtCzk(p.price),
        chg ? el("span", { class: "small " + (chg < 0 ? "chg-down" : "chg-up") }, "  ", fmtPct(chg)) : null),
      el("div", { class: "reason" },
        p.days > 1 ? `Běžně ${fmtCzk(p.median30)} · min ${fmtCzk(p.min_price)}` : "První měření"),
      p.is_all_time_low ? el("div", {}, el("span", { class: "badge deal" }, "Nejnižší cena")) : null)
  );
}

function renderProducts() {
  const q = normalize($("#q").value || "");
  const wid = $("#f-watch").value;
  const sort = $("#f-sort").value;
  let items = state.index.products.filter((p) => (!wid || p.watches.includes(wid)) && (!q || normalize(p.name).includes(q)));
  const by = {
    vs_median: (a, b) => a.vs_median30_pct - b.vs_median30_pct,
    change: (a, b) => a.change_pct - b.change_pct,
    price_asc: (a, b) => a.price - b.price,
    price_desc: (a, b) => b.price - a.price,
    name: (a, b) => a.name.localeCompare(b.name, "cs"),
  }[sort];
  items.sort((a, b) => (a.stale - b.stale) || by(a, b));
  $("#products-count").textContent = state.index.products.length || "";
  const grid = $("#product-grid");
  grid.replaceChildren();
  if (!state.index.products.length) grid.append($("#empty-tpl").content.cloneNode(true));
  else if (!items.length) grid.append(el("div", { class: "empty" }, "Nic neodpovídá filtru."));
  items.slice(0, state.shown).forEach((p) => grid.append(productCard(p)));
  $("#more").hidden = items.length <= state.shown;
}

/* ------------------------------------------------------------ detail + graf */

const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const SERIES = ["#0f766e", "#c2410c", "#4f46e5", "#be185d", "#a16207", "#0369a1"];

async function fetchHistory(id) {
  const r = await fetch(`data/products/${id}.json`, { cache: "no-cache" });
  return r.ok ? r.json() : null;
}

function drawChart(datasets, labels) {
  if (state.chart) state.chart.destroy();
  if (!window.Chart) { $(".chart-box").textContent = "Graf se nepodařilo načíst."; return; }
  const grid = css("--border"), text = css("--muted");
  state.chart = new Chart($("#d-chart"), {
    type: "line",
    data: { labels: labels.map(fmtDate), datasets },
    options: {
      responsive: true, maintainAspectRatio: false, spanGaps: true,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: datasets.length > 1, labels: { color: text, boxWidth: 12 } },
        tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${fmtCzk(c.parsed.y)}` } },
      },
      scales: {
        x: { ticks: { color: text, maxTicksLimit: 8 }, grid: { color: grid } },
        y: { ticks: { color: text, callback: (v) => fmtCzk(v) }, grid: { color: grid } },
      },
    },
  });
}

function stat(label, value) { return el("div", { class: "stat" }, el("span", { class: "muted small" }, label), el("b", {}, value)); }

async function openProduct(id) {
  const dlg = $("#detail");
  const p = state.index.products.find((x) => x.id === id);
  const data = await fetchHistory(id);
  if (!data) return;
  $("#d-title").textContent = data.name;
  $("#d-meta").replaceChildren(
    img(data.image, data.name),
    stat("Cena teď", fmtCzk(data.history.at(-1)[1])),
    p ? stat("Běžná cena (30 dní)", fmtCzk(p.median30)) : null,
    stat("Minimum", fmtCzk(Math.min(...data.history.map((h) => h[1])))),
    stat("Maximum", fmtCzk(Math.max(...data.history.map((h) => h[1])))),
    el("a", { class: "btn primary", href: data.url, target: "_blank", rel: "noopener" }, `Do obchodu (${data.shop})`)
  );
  $("#d-table").replaceChildren(p?.anomaly ? el("p", { class: "reason" }, p.anomaly.reason) : "");
  dlg.showModal();
  drawChart([{ label: data.shop, data: data.history.map((h) => h[1]), borderColor: css("--accent"),
    backgroundColor: "transparent", borderWidth: 2, pointRadius: data.history.length > 40 ? 0 : 2, stepped: true }],
    data.history.map((h) => h[0]));
}

async function openWatch(w) {
  const dlg = $("#detail");
  const items = productsOf(w.id).sort((a, b) => a.price - b.price);
  const top = items.slice(0, 6);
  const histories = (await Promise.all(top.map((p) => fetchHistory(p.id)))).filter(Boolean);
  const labels = [...new Set(histories.flatMap((h) => h.history.map((x) => x[0])))].sort();
  const datasets = histories.map((h, i) => {
    const m = Object.fromEntries(h.history);
    return {
      label: `${h.name.slice(0, 40)}${h.name.length > 40 ? "…" : ""} (${h.shop})`,
      data: labels.map((d) => m[d] ?? null),
      borderColor: SERIES[i % SERIES.length], backgroundColor: "transparent",
      borderWidth: i === 0 ? 2.5 : 1.5, pointRadius: labels.length > 40 ? 0 : 2, stepped: true,
    };
  });
  $("#d-title").textContent = `${TYPE_LABEL[w.type]}: ${w.name}`;
  $("#d-meta").replaceChildren(
    stat("Produktů", String(items.length)),
    items[0] ? stat("Nejlevněji teď", `${fmtCzk(items[0].price)} · ${items[0].shop}`) : null,
    el("span", { class: "muted small" }, items.length > 6 ? "Graf ukazuje 6 nejlevnějších nabídek." : "")
  );
  $("#d-table").replaceChildren(el("table", {},
    el("tr", {}, el("th", {}, "Produkt"), el("th", {}, "Obchod"), el("th", {}, "Cena"), el("th", {}, "Dnes")),
    items.slice(0, 30).map((p) => el("tr", {},
      el("td", {}, el("a", { href: p.url, target: "_blank", rel: "noopener" }, p.name)),
      el("td", {}, p.shop), el("td", { class: "num" }, fmtCzk(p.price)),
      el("td", { class: "num " + (p.change_pct < 0 ? "chg-down" : p.change_pct > 0 ? "chg-up" : "") }, p.change_pct ? fmtPct(p.change_pct) : "–")))));
  dlg.showModal();
  drawChart(datasets, labels);
}

/* ------------------------------------------------------------ záložky */

function switchTab(name) {
  $$(".tabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === name)));
  $$(".tab").forEach((t) => { t.hidden = t.id !== `tab-${name}`; });
  try { localStorage.setItem("tab", name); } catch (_) { /* nevadí */ }
}

document.addEventListener("DOMContentLoaded", () => {
  $$(".tabs button").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  let saved = null;
  try { saved = localStorage.getItem("tab"); } catch (_) { /* nevadí */ }
  if (saved && $(`#tab-${saved}`)) switchTab(saved);
  $("#q").addEventListener("input", () => { state.shown = 48; renderProducts(); });
  $("#f-watch").addEventListener("change", () => { state.shown = 48; renderProducts(); });
  $("#f-sort").addEventListener("change", renderProducts);
  $("#more").addEventListener("click", () => { state.shown += 48; renderProducts(); });
  $("#d-close").addEventListener("click", () => $("#detail").close());
  $("#detail").addEventListener("click", (e) => { if (e.target.id === "detail") e.target.close(); });
  setupForm();
  load();
});
