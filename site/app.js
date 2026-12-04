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


/* ------------------------------------------------------------ druh zboží a značka */

/* Druh se pozná z názvu produktu (silné signály) a jinak ze sledování, ze kterého
 * produkt pochází. Pravidla běží na normalizovaném textu (malá písmena, bez diakritiky). */
const KINDS = [
  ["Příslušenství", /\b(kabel|nabijec\w*|kryt|pouzdr\w*|obal|mys|mouse|klavesnic\w*|keyboard|adapter|ochranne sklo|tvrzene sklo|powerbank\w*|drzak)\b/, null],
  ["Kávovary", /\b(kavovar\w*|espress\w*)\b/, /kavovar|espress/],
  ["Sluchátka a audio", /\b(sluchat\w*|airpods|buds|headset|reproduktor\w*|soundbar)\b/, /sluchat|airpods|audio/],
  ["Chytré hodinky", /\b(watch\w*|hodinky|band)\b/, /hodinky|watch/],
  ["Tablety", /\b(ipad|tab|galaxytab|pad|tablet\w*|ctecka|ctecky)\b/, /tablet|ipad/],
  ["Notebooky a PC", /\b(macbook|notebook\w*|laptop|thinkpad|ideapad|vivobook|zenbook|omen|chromebook|imac)\b/, /notebook|macbook|pc\b/],
  ["Monitory", /\b(monitor\w*|ultragear|thinkvision)\b/, /monitor/],
  ["Televize", /\b(televiz\w*|tv)\b/, /televiz|\btv\b/],
  ["Foto", /\b(fotoapar\w*|objektiv\w*|bezzrcad\w*)\b/, /foto/],
  ["Konzole a hry", /\b(playstation|xbox|nintendo|ps5|konzol\w*|ovladac|controller|gamepad)\b/, /konzol|gaming|switch|herni/],
  ["Telefony", /\b(iphone|smartphone|mobilni telefon|redmi note|galaxy [sazm]\d+\w*|pixel \d+\w*|5g)\b/, /telefon|mobil|iphone|samsung|xiaomi/],
];
const OTHER = "Ostatní";
const ACCESSORY = KINDS[0][0];

const BRANDS = {
  apple: "Apple", iphone: "Apple", ipad: "Apple", macbook: "Apple", airpods: "Apple", imac: "Apple",
  samsung: "Samsung", galaxy: "Samsung", xiaomi: "Xiaomi", redmi: "Xiaomi", poco: "Xiaomi",
  google: "Google", pixel: "Google", motorola: "Motorola", moto: "Motorola", honor: "Honor", huawei: "Huawei",
  oneplus: "OnePlus", nothing: "Nothing", realme: "Realme", oppo: "Oppo", vivo: "Vivo", nokia: "Nokia",
  tcl: "TCL", zte: "ZTE", doogee: "Doogee", blackview: "Blackview", ulefone: "Ulefone", cat: "CAT",
  sony: "Sony", playstation: "Sony", microsoft: "Microsoft", xbox: "Microsoft", nintendo: "Nintendo",
  lenovo: "Lenovo", thinkpad: "Lenovo", thinkvision: "Lenovo", ideapad: "Lenovo", legion: "Lenovo", thinktab: "Lenovo",
  hp: "HP", omen: "HP", hyperx: "HP", dell: "Dell", alienware: "Dell", asus: "Asus", rog: "Asus", zenbook: "Asus", vivobook: "Asus",
  acer: "Acer", predator: "Acer", msi: "MSI", gigabyte: "Gigabyte", lg: "LG", ultragear: "LG", philips: "Philips",
  aoc: "AOC", iiyama: "iiyama", benq: "BenQ", hisense: "Hisense", panasonic: "Panasonic",
  nikon: "Nikon", canon: "Canon", fujifilm: "Fujifilm", olympus: "Olympus", gopro: "GoPro", dji: "DJI",
  jbl: "JBL", bose: "Bose", sennheiser: "Sennheiser", marshall: "Marshall", beats: "Beats", logitech: "Logitech",
  razer: "Razer", redragon: "Redragon", steelseries: "SteelSeries", garmin: "Garmin", amazfit: "Amazfit", suunto: "Suunto",
  delonghi: "De'Longhi", krups: "Krups", nivona: "Nivona", jura: "Jura", siemens: "Siemens", saeco: "Saeco",
  melitta: "Melitta", sencor: "Sencor", gaggia: "Gaggia", sage: "Sage", lelit: "Lelit",
  smeg: "Smeg", bosch: "Bosch", tefal: "Tefal", rowenta: "Rowenta", electrolux: "Electrolux", ecovacs: "Ecovacs",
  anker: "Anker", soundcore: "Anker", belkin: "Belkin", niceboy: "Niceboy", iget: "iGET", carneo: "Carneo",
  wacom: "Wacom", tonsil: "Tonsil", hibrew: "HiBREW", baseus: "Baseus", ugreen: "Ugreen", epico: "Epico",
  panzerglass: "PanzerGlass", endorfy: "Endorfy", leica: "Leica", timemore: "Timemore", bialetti: "Bialetti",
  roborock: "Roborock", dyson: "Dyson", tesla: "Tesla", eta: "ETA", lauben: "Lauben", gorenje: "Gorenje",
};
const SHOP_BRAND = { "istyle.cz": "Apple" };

function kindOf(p) {
  if (p.kind !== undefined) return p.kind;
  const name = ` ${normalize(p.name)} `;
  // příslušenství jen podle začátku názvu („Kabel Apple…“), ne „AirPods s nabíjecím pouzdrem“
  const head = ` ${name.trim().split(" ").slice(0, 4).join(" ")} `;
  let kind = KINDS.find(([k, byName]) => byName.test(k === ACCESSORY ? head : name))?.[0];
  if (!kind) {
    const watches = (state.index.watches || []).filter((w) => w.type !== "model" && p.watches.includes(w.id));
    for (const w of watches) {
      const text = normalize(`${w.name} ${w.url || ""}`);
      kind = KINDS.find(([, , byWatch]) => byWatch && byWatch.test(text))?.[0];
      if (kind) break;
    }
  }
  return (p.kind = kind || OTHER);
}

function brandOf(p) {
  if (p.brand !== undefined) return p.brand;
  const words = normalize(p.name.replace(/'/g, "")).split(" ");
  const hit = words.find((w) => BRANDS[w]);
  if (hit) return (p.brand = BRANDS[hit]);
  if (words[0] === "watch") return (p.brand = "Apple"); // „WATCH SE 3 44 …“ na Comforu
  return (p.brand = SHOP_BRAND[p.shop] || OTHER);
}

function countBy(items, fn) {
  const m = new Map();
  for (const p of items) m.set(fn(p), (m.get(fn(p)) || 0) + 1);
  // „Ostatní“ vždy na konec, jinak podle počtu
  return [...m].sort((a, b) => (a[0] === OTHER) - (b[0] === OTHER) || b[1] - a[1] || a[0].localeCompare(b[0], "cs"));
}

function fillSelect(sel, allLabel, entries) {
  const current = sel.value;
  sel.replaceChildren(el("option", { value: "" }, allLabel),
    ...entries.map(([v, n]) => el("option", { value: v }, `${v} (${n})`)));
  sel.value = entries.some(([v]) => v === current) ? current : "";
}


/* ------------------------------------------------------------ stejný model v různých obchodech */

/* 5G zůstává v klíči jen u Redmi a Poco, kde „Redmi Note 17“ a „Redmi Note 17 5G“ jsou jiné
 * telefony. Jinde ho obchody píšou nahodile (Datart „Galaxy Z Fold8 Ultra 5G“, MP bez 5G).
 * Klíč modelu = značka + druh + slova názvu před první kapacitou („…S26 Ultra 12GB/256GB Black“
 * → „galaxy s26 ultra“). Kapacita (největší GB/TB) se porovnává zvlášť: když ji obchod
 * neuvádí (iStyle „iPhone 17 Pro“), sedí na všechny varianty. Barvy za kapacitou se ignorují. */
const MODEL_DROP = new Set([
  "4g", "lte", "nfc", "dual", "sim", "ds", "mobilni", "telefon", "chytry", "chytre", "smartphone",
  "sluchatka", "bezdratova", "reproduktor", "kavovar", "poloautomaticky", "automaticky", "konzole", "herni",
  "notebook", "tablet", "hodinky", "fotoaparat", "monitor", "televize", "novy", "nova", "nove",
]);
const COLORS = /^(cern\w*|bil\w*|modr\w*|sed\w*|stribrn\w*|zlat\w*|zelen\w*|fialov\w*|ruzov\w*|cerven\w*|oranzov\w*|zlut\w*|black|white|blue|gr[ae]y|silver|gold|green|purple|violet|pink|red|orange|yellow|graphite|midnight|starlight|titan\w*|cobalt|lavender|mint|navy|cream|beige)$/;

function modelInfo(p) {
  if (p.model !== undefined) return p.model;
  const brand = brandOf(p);
  const text = p.name.replace(/\+/g, " plus ").replace(/'/g, "");
  const toks = normalize(text).split(" ").filter(Boolean);
  let storage = null, head = [], cut = false;
  for (const t of toks) {
    const m = t.match(/^(\d+(?:\.\d+)?)(gb|tb)$/);
    if (m) {
      const gb = +m[1] * (m[2] === "tb" ? 1024 : 1);
      if (gb >= 32 && (storage == null || gb > storage)) storage = gb; // menší čísla jsou RAM
      cut = true;
      continue;
    }
    if (cut || COLORS.test(t)) { cut = true; continue; }
    if (BRANDS[t] && BRANDS[t] === brand && !/^(iphone|ipad|macbook|airpods|imac|galaxy|redmi|poco|pixel|playstation|xbox|thinkpad|ideapad|legion|rog|zenbook|vivobook|omen|ultragear|thinkvision|predator)$/.test(t)) continue;
    if (MODEL_DROP.has(t) || /^(19|20)\d\d$/.test(t)) continue;
    if (t === "5g" && !head.some((h) => h === "redmi" || h === "poco")) continue;
    head.push(t);
  }
  const ok = brand !== OTHER && (head.length >= 2 || head.some((t) => /\d/.test(t))) && kindOf(p) !== ACCESSORY;
  return (p.model = ok ? { key: `${brand}|${kindOf(p)}|${head.join(" ")}`, storage } : null);
}

let modelGroups = null;
function sameModel(p) {
  const m = modelInfo(p);
  if (!m) return [p];
  if (!modelGroups) {
    modelGroups = new Map();
    for (const x of state.index.products) {
      const mi = modelInfo(x);
      if (!mi || x.stale) continue;
      if (!modelGroups.has(mi.key)) modelGroups.set(mi.key, []);
      modelGroups.get(mi.key).push(x);
    }
  }
  const all = modelGroups.get(m.key) || [p];
  const res = all.filter((x) => x === p || m.storage == null || modelInfo(x).storage == null || modelInfo(x).storage === m.storage);
  if (!res.includes(p)) res.push(p);
  // stejná nabídka ve dvou sledovaných kategoriích obchodu se ukáže jen jednou
  const seen = new Set();
  return res.sort((a, b) => (a === p ? -1 : b === p ? 1 : 0)).filter((x) => {
    const k = `${x.shop}|${x.name}|${x.price}`;
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  }).sort((a, b) => a.price - b.price);
}

function offersSummary(p) {
  const offers = sameModel(p);
  const shops = new Set(offers.map((o) => o.shop));
  return { offers, shops: shops.size, cheapest: offers[0] };
}

/* ------------------------------------------------------------ produkty */

function renderFilters() {
  const sel = $("#f-watch");
  const current = sel.value;
  sel.replaceChildren(el("option", { value: "" }, "Všechna sledování"),
    ...(state.index.watches || []).map((w) => el("option", { value: w.id }, `${TYPE_LABEL[w.type]}: ${w.name}`)));
  sel.value = current;
  renderKindChips();
}

function renderKindChips() {
  const box = $("#kind-chips");
  const active = $("#f-kind").value;
  const live = state.index.products.filter((p) => !p.stale);
  box.replaceChildren(
    ...[["", live.length], ...countBy(live, kindOf)].map(([k, n]) =>
      el("button", { type: "button", class: "chip", "aria-pressed": String(k === active),
        onclick: () => { $("#f-kind").value = k; $("#f-brand").value = ""; state.shown = 48; renderProducts(); } },
        k || "Vše", el("span", { class: "count" }, n))));
}

function compareLine(p) {
  const { offers, shops, cheapest } = offersSummary(p);
  if (shops < 2) return offers.length > 1 ? el("div", { class: "cmp" }, `${offers.length} varianty/barvy, od ${fmtCzk(cheapest.price)}`) : null;
  return el("div", { class: "cmp" + (cheapest.price >= p.price ? " best" : "") },
    cheapest.price >= p.price ? `Nejlevněji z ${shops} obchodů` : `V ${shops} obchodech, od ${fmtCzk(cheapest.price)} (${cheapest.shop})`);
}

function productCard(p) {
  const chg = p.change_pct || 0;
  return el("button", { class: "card" + (p.anomaly ? " deal" : ""), type: "button", onclick: () => openProduct(p.id) },
    el("div", { class: "img" }, img(p.image, p.name), p.anomaly ? el("span", { class: "pill" }, `−${Math.round(p.anomaly.drop_pct)} %`) : null),
    el("div", { class: "body" },
      el("div", { class: "shop" }, p.shop, " · ", kindOf(p), p.stale ? " · neaktuální" : ""),
      el("div", { class: "name", title: p.name }, p.name),
      el("div", { class: "price" }, fmtCzk(p.price),
        chg ? el("span", { class: "small " + (chg < 0 ? "chg-down" : "chg-up") }, "  ", fmtPct(chg)) : null),
      el("div", { class: "reason" },
        p.days > 1 ? `Běžně ${fmtCzk(p.median30)} · min ${fmtCzk(p.min_price)}` : "První měření"),
      compareLine(p),
      p.is_all_time_low ? el("div", {}, el("span", { class: "badge deal" }, "Nejnižší cena")) : null)
  );
}

function renderProducts() {
  const q = normalize($("#q").value || "");
  const wid = $("#f-watch").value;
  const sort = $("#f-sort").value;
  const base = state.index.products.filter((p) => (!wid || p.watches.includes(wid)) && (!q || normalize(p.name).includes(q)));
  const kindSel = $("#f-kind");
  fillSelect(kindSel, "Všechny druhy", countBy(base, kindOf));
  const kind = kindSel.value;
  const ofKind = base.filter((p) => !kind || kindOf(p) === kind);
  const brandSel = $("#f-brand");
  fillSelect(brandSel, "Všechny značky", countBy(ofKind, brandOf));
  const brand = brandSel.value;
  renderKindChips();
  let items = ofKind.filter((p) => !brand || brandOf(p) === brand);
  if ($("#f-merge").checked) {
    // ze stejného modelu (a kapacity) ukázat jen nejlevnější nabídku
    const seen = new Set();
    items = items.slice().sort((a, b) => a.price - b.price).filter((p) => {
      const m = modelInfo(p);
      if (!m || p.stale) return true;
      const k = `${m.key}|${m.storage ?? ""}`;
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    });
  }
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
  const offers = p ? sameModel(p) : [];
  const others = offers.filter((o) => o.id !== id);
  $("#d-table").replaceChildren(
    p?.anomaly ? el("p", { class: "reason" }, p.anomaly.reason) : "",
    others.length ? el("h4", { class: "cmp-head" }, `Stejný model v ${new Set(offers.map((o) => o.shop)).size > 1 ? "obchodech" : "dalších barvách"}`) : "",
    others.length ? el("table", {},
      el("tr", {}, el("th", {}, "Obchod"), el("th", {}, "Nabídka"), el("th", {}, "Cena"), el("th", {}, "Dnes")),
      offers.map((o) => el("tr", { class: o.id === id ? "current" : "" },
        el("td", {}, o.shop, o === offers[0] ? [" ", el("span", { class: "badge deal" }, "nejlevněji")] : null),
        el("td", {}, o.id === id ? o.name : el("a", { href: "#", onclick: (e) => { e.preventDefault(); openProduct(o.id); } }, o.name)),
        el("td", { class: "num" }, fmtCzk(o.price)),
        el("td", { class: "num " + (o.change_pct < 0 ? "chg-down" : o.change_pct > 0 ? "chg-up" : "") }, o.change_pct ? fmtPct(o.change_pct) : "–")))) : "",
    others.length ? el("p", { class: "muted small" }, "Párováno podle značky, modelu a kapacity z názvu. Barva se nerozlišuje, v obchodě se cena podle barvy může lišit.") : "");
  if (!dlg.open) dlg.showModal();
  // graf: nejlevnější cena v každém obchodě (max. 6 obchodů)
  const byShop = new Map();
  for (const o of offers) if (!byShop.has(o.shop)) byShop.set(o.shop, []);
  for (const o of offers) byShop.get(o.shop).push(o.id);
  if (byShop.size > 1) {
    const shops = [...byShop].slice(0, 6);
    const hist = await Promise.all(shops.map(([, ids]) => Promise.all(ids.slice(0, 8).map((i) => (i === id ? data : fetchHistory(i))))));
    const series = shops.map(([shop], i) => {
      const day = {};
      for (const h of hist[i].filter(Boolean)) for (const [d, v] of h.history) day[d] = Math.min(day[d] ?? Infinity, v);
      return [shop, day];
    });
    const labels = [...new Set(series.flatMap(([, d]) => Object.keys(d)))].sort();
    drawChart(series.map(([shop, day], i) => ({
      label: shop, data: labels.map((d) => day[d] ?? null), borderColor: shop === data.shop ? css("--accent") : SERIES[(i + 1) % SERIES.length],
      backgroundColor: "transparent", borderWidth: shop === data.shop ? 2.5 : 1.5, pointRadius: labels.length > 40 ? 0 : 2, stepped: true })), labels);
    return;
  }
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
  $("#f-kind").addEventListener("change", () => { $("#f-brand").value = ""; state.shown = 48; renderProducts(); });
  $("#f-brand").addEventListener("change", () => { state.shown = 48; renderProducts(); });
  $("#f-sort").addEventListener("change", renderProducts);
  try { $("#f-merge").checked = localStorage.getItem("merge") !== "0"; } catch (_) { /* nevadí */ }
  $("#f-merge").addEventListener("change", (e) => {
    try { localStorage.setItem("merge", e.target.checked ? "1" : "0"); } catch (_) { /* nevadí */ }
    state.shown = 48; renderProducts();
  });
  $("#more").addEventListener("click", () => { state.shown += 48; renderProducts(); });
  $("#d-close").addEventListener("click", () => $("#detail").close());
  $("#detail").addEventListener("click", (e) => { if (e.target.id === "detail") e.target.close(); });
  setupForm();
  load();
});
