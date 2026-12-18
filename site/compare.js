/* India Data Finder: Compare.
   Pick a table (data/compare/index.json), pick up to 8 states or items, and see them as lines.
   Values, % change or an index; a range of years or months; a CSV of what is shown.
   Tables are written by pipeline/rbi_tables.py (yearly), pipeline/mospi.py (monthly, with
   periods such as "2026-11") and pipeline/district_income.py (kind "districts": rows named
   "Patna (Bihar)", with notes and sources for each state). No libraries: the chart is plain SVG.
   The address bar keeps the choices: ?t=<table>&s=<name>|<name>&x=value|change|index&from=&to= */
(function () {
  "use strict";

  const VERSION = document.querySelector('meta[name="version"]').content;
  const MAX = 8;
  // Categorical slots, stepped for a dark surface and checked for colour-blind separation on
  // this site's panel colour (#051315). Colour follows the series, never its position.
  const COLORS = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];
  // Union territories and units that no longer exist: left out of the default picks, which
  // compare states.
  const NOT_STATES = new Set(["All States and UTs", "All States", "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu",
    "Dadra and Nagar Haveli", "Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry", "All India"]);
  // Place names, so "kerala income" finds the income tables and picks Kerala.
  const PLACES = ["Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram",
    "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal", "Andaman and Nicobar Islands", "Chandigarh", "Delhi", "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry"];
  let wantedPlace = null;   // a place named in the table search, picked when the table opens
  let typed = new Set();    // the words last searched for, so "patna income" opens with Patna picked
  let shownState = "";      // district tables: the state whose districts are offered
  const $ = (id) => document.getElementById(id);
  const el = {
    tq: $("tq"), list: $("table-list"), form: $("table-form"),
    pick: $("series-pick"), label: $("series-label"), note: $("series-note"), chips: $("series-chips"), clear: $("series-clear"),
    filters: $("view-filters"), from: $("from"), to: $("to"),
    intro: $("cmp-intro"), counts: $("cmp-counts"), block: $("chart-block"), empty: $("cmp-empty"),
    title: $("chart-title"), sub: $("chart-sub"), legend: $("legend"), wrap: $("chart-wrap"), svg: $("chart"), tip: $("tip"),
    chartNote: $("chart-note"), csv: $("csv"), copy: $("copy-link"), copied: $("copied"), numbers: $("numbers"), source: $("source"),
    stateBox: $("state-box"), state: $("district-state"), allCsv: $("all-csv"), cover: $("coverage"), coverTable: $("coverage-table"), coverMissing: $("coverage-missing"),
    foot: $("footnotes"), footTitle: $("footnotes-title"), footList: $("footnote-list"), footMore: $("footnote-more"),
  };

  let index = null;         // { books, tables }
  let table = null;         // the loaded table
  let chosen = [];          // selected row names, in the order chosen
  let colorOf = new Map();  // row name -> slot, kept while the table stays the same
  let mode = "value";
  let range = [0, 0];       // indices into table.x (unique periods)
  let active = -1;          // highlighted entry in the table list
  let hover = -1;           // crosshair position (index into the shown periods)

  // ---------- helpers ----------
  const fmtNum = (v, digits) => v.toLocaleString("en-IN", { maximumFractionDigits: digits, minimumFractionDigits: 0 });
  function fmt(v) {
    if (v == null || !isFinite(v)) return "–";
    if (mode !== "value") return fmtNum(v, 1) + (mode === "change" ? "%" : "");
    const a = Math.abs(v);
    return fmtNum(v, a >= 1000 ? 0 : a >= 100 ? 1 : 2);
  }
  // A period as shown: monthly tables store "2026-11" and show "Nov 2026".
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const when = (p, t) => ((t || table).freq === "month" ? `${MONTHS[p.slice(5) - 1]} ${p.slice(0, 4)}` : p);
  const perYear = () => (table.freq === "month" ? 12 : 1);
  // What the publisher calls the table: the RBI numbers its tables, MoSPI does not.
  const ref = (t) => (t.freq === "month" ? "Monthly" : t.kind === "districts" ? `${t.states.length} state${t.states.length === 1 ? "" : "s and UTs"}` : `Table ${t.number}`);
  const byDistrict = () => table.kind === "districts";
  // "Patna (Bihar)" is shown as "Patna" while everything on the chart is in Bihar.
  const short = (name) => name.replace(/ \([^()]*\)$/, "");
  const chosenStates = () => [...new Set(chosen.map((n) => table.byName.get(n).state))];
  const shown = (name) => (byDistrict() && chosenStates().length === 1 && !table.byName.get(name).total ? short(name) : name);
  const changeWords = () => (table.freq === "month" ? "% change from a year earlier" : "% change from the year before");
  const words = (s) => s.toLowerCase().normalize("NFKD").replace(/[^\w\s-]/g, " ").split(/\s+/).filter(Boolean);
  function text(tag, cls, content) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (content != null) n.textContent = content;
    return n;
  }
  const svgNS = "http://www.w3.org/2000/svg";
  function s(tag, attrs, content) {
    const n = document.createElementNS(svgNS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (content != null) n.textContent = content;
    return n;
  }

  // ---------- table search ----------
  function matches(q) {
    let text = " " + words(q).join(" ") + " ";
    wantedPlace = null;
    typed = new Set(words(q));
    for (const place of PLACES) {
      const key = " " + words(place).join(" ") + " ";
      if (text.includes(key)) { wantedPlace = place; text = text.replace(key, " "); break; }
    }
    const qs = text.split(" ").filter(Boolean);
    const books = index.books;
    // District tables come after the rest unless districts are asked for: "bihar" means the state first.
    const last = (t) => (t.kind === "districts" && !qs.some((w) => /^distr|ddp$/.test(w)) ? 1 : 0);
    return index.tables
      .map((t) => {
        if (wantedPlace && t.kind !== "states" && !(t.states || []).includes(wantedPlace)) return [t, -1];
        const title = words(t.title);
        const alias = words(t.alias || "");
        const hay = words(`${t.title} ${books[t.book].short} ${t.freq === "month" ? "monthly" : `table ${t.number} yearly annual`} ${t.unit} ${t.kind === "states" ? "state states statewise" : t.kind === "districts" ? "district districts districtwise" : "india national all india"} ${t.words || ""}`);
        let score = 0;
        for (const w of qs) {
          if (alias.includes(w)) score += 5;                     // the title spells out a short form (GDP)
          else if (title.includes(w)) score += 4;                // in the title counts most
          else if (title.some((h) => h.startsWith(w))) score += 3;
          else if (hay.includes(w)) score += 2;
          else if (w.length >= 3 && hay.some((h) => h.startsWith(w))) score += 1;
          else return [t, -1];
        }
        return [t, score];
      })
      .filter(([, sc]) => sc >= 0)
      .sort((a, b) => last(a[0]) - last(b[0]) || b[1] - a[1] || a[0].book.localeCompare(b[0].book) || a[0].number - b[0].number)
      .map(([t]) => t);
  }

  // The box holds the open table's title until something is typed; then the list is every table,
  // not just the ones that match that title.
  const browsing = () => Boolean(table) && el.tq.value === table.title;

  function showList(open) {
    const found = matches(open && browsing() ? "" : el.tq.value);
    el.list.replaceChildren();
    if (!open) { el.list.hidden = true; el.tq.setAttribute("aria-expanded", "false"); return; }
    let lastBook = null;
    if (found.length) {
      const all = index.tables.length;
      const count = text("li", "list-count", found.length === all ? `All ${all} tables. Type to narrow the list.` : `${found.length} of ${all} tables`);
      count.setAttribute("role", "presentation");
      el.list.append(count);
    }
    found.forEach((t, i) => {
      if (t.book !== lastBook) {
        el.list.append(text("li", "list-group", index.books[t.book].short));
        lastBook = t.book;
      }
      const li = text("li", "option");
      li.id = `opt-${t.id}`;
      li.setAttribute("role", "option");
      li.dataset.id = t.id;
      li.dataset.i = i;
      li.append(text("span", "opt-title", t.title));
      li.append(text("span", "opt-meta muted", `${ref(t)} · ${t.from === t.to ? when(t.from, t) : `${when(t.from, t)} to ${when(t.to, t)}`}${t.unit ? " · " + t.unit : ""}`));
      el.list.append(li);
    });
    if (!found.length) el.list.append(text("li", "list-group", "No table matches. Try a broader word."));
    active = found.length ? Math.max(0, Math.min(active, found.length - 1)) : -1;
    markActive();
    el.list.hidden = false;
    el.tq.setAttribute("aria-expanded", "true");
  }
  function options() { return [...el.list.querySelectorAll(".option")]; }
  function markActive() {
    options().forEach((o, i) => o.setAttribute("aria-selected", i === active ? "true" : "false"));
    const cur = options()[active];
    if (cur) { el.tq.setAttribute("aria-activedescendant", cur.id); cur.scrollIntoView({ block: "nearest" }); }
    else el.tq.removeAttribute("aria-activedescendant");
  }

  el.tq.addEventListener("input", () => { active = 0; showList(true); });
  let justFocused = false;
  function openList() {
    if (browsing()) active = Math.max(0, matches("").findIndex((t) => t.id === table.id));   // start at the open table
    showList(true);
  }
  el.tq.addEventListener("focus", () => { justFocused = true; openList(); if (browsing()) el.tq.select(); });
  el.tq.addEventListener("click", () => {
    if (el.list.hidden) openList();
    if (justFocused && browsing()) el.tq.select();   // so typing replaces the title
    justFocused = false;
  });
  el.tq.addEventListener("keydown", (e) => {
    const n = options().length;
    if (e.key === "ArrowDown") { e.preventDefault(); if (el.list.hidden) showList(true); active = Math.min(n - 1, active + 1); markActive(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); active = Math.max(0, active - 1); markActive(); }
    else if (e.key === "Escape") { showList(false); }
  });
  el.form.addEventListener("submit", (e) => {
    e.preventDefault();
    const cur = options()[active];
    if (cur) choose(cur.dataset.id);
  });
  el.list.addEventListener("pointerdown", (e) => e.preventDefault());   // keep focus in the box
  el.list.addEventListener("click", (e) => {
    const o = e.target.closest(".option");
    if (o) choose(o.dataset.id);
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".picker")) showList(false);
  });

  // ---------- loading a table ----------
  async function load(id) {
    const r = await fetch(`data/compare/${id}.json?v=${VERSION}`);
    if (!r.ok) throw new Error(`table ${id}: ${r.status}`);
    const t = await r.json();
    // Unique periods in order (a period appears twice where the base year changes).
    t.x = [];
    for (const p of t.periods) if (!t.x.includes(p)) t.x.push(p);
    t.byName = new Map(t.rows.map((row) => [row.name, row]));
    return t;
  }

  async function choose(id, state) {
    showList(false);
    el.tq.blur();
    try {
      table = await load(id);
    } catch (err) {
      showEmpty("That table could not be loaded. Try another, or reload the page.");
      return;
    }
    el.tq.value = table.title;
    colorOf = new Map();
    chosen = [];
    const names = table.rows.map((r) => r.name);
    const wanted = (state && state.s || []).filter((n) => table.byName.has(n)).slice(0, MAX);
    if (byDistrict()) {
      const named = state ? [] : table.rows.filter((row) => !row.total && words(short(row.name)).every((w) => typed.has(w)) && (!wantedPlace || row.state === wantedPlace));
      const first = wanted.length ? table.byName.get(wanted[0]) : named[0];
      shownState = first ? first.state : table.coverage.some((c) => c.state === wantedPlace) ? wantedPlace : fullest();
      if (!wanted.length && named.length) wanted.push(...named.slice(0, MAX).map((row) => row.name));
    }
    (wanted.length ? wanted : defaults()).forEach(add);
    if (!wanted.length && wantedPlace && table.byName.has(wantedPlace) && !chosen.includes(wantedPlace)) {
      if (chosen.length >= MAX) remove(chosen[chosen.length - 1]);
      add(wantedPlace);
    }
    wantedPlace = null;
    mode = state && ["value", "change", "index"].includes(state.x) ? state.x : "value";
    const fi = state && state.from ? table.x.indexOf(state.from) : -1;
    const ti = state && state.to ? table.x.indexOf(state.to) : -1;
    range = [fi >= 0 ? fi : 0, ti >= 0 ? ti : table.x.length - 1];
    if (range[0] > range[1]) range = [0, table.x.length - 1];
    void names;
    buildControls();
    draw();
  }

  // Start with something worth looking at: for a state table, All India and the states with the
  // highest and lowest latest value; otherwise the first row.
  function defaults() {
    if (byDistrict()) {
      // The state's latest year: its highest and lowest district, with the whole state between them
      // where the figures are per person.
      const rows = table.rows.filter((row) => row.state === shownState);
      const last = Math.max(...rows.map((row) => row.values.findLastIndex((v) => v != null)));
      const ds = rows.filter((row) => !row.total && row.values[last] != null).sort((a, b) => b.values[last] - a.values[last]);
      const whole = rows.find((row) => row.total);
      return [ds[0], /^Per Capita/.test(table.title) ? whole : null, ds[ds.length - 1]].filter(Boolean).map((row) => row.name);
    }
    if (table.kind !== "states") return [table.rows[0].name];
    const latest = (row) => { for (let i = row.values.length - 1; i >= 0; i--) if (row.values[i] != null) return [i, row.values[i]]; return null; };
    const last = Math.max(...table.rows.map((r) => (latest(r) || [-1])[0]));
    const states = table.rows.filter((r) => !NOT_STATES.has(r.name) && latest(r) && latest(r)[0] === last);
    states.sort((a, b) => latest(b)[1] - latest(a)[1]);
    const total = ["All India", "All States and UTs", "All States"].find((n) => table.byName.has(n));
    const out = total ? [total] : [];
    if (states.length) out.push(states[0].name);
    if (states.length > 1) out.push(states[states.length - 1].name);
    return out;
  }

  // The state with the most years of figures, to open a district table on.
  function fullest() {
    const years = (st) => { const row = table.rows.find((x) => x.state === st); return row.values.filter((v) => v != null).length; };
    return table.coverage.map((c) => c.state).sort((a, b) => years(b) - years(a))[0];
  }

  function add(name) {
    if (chosen.includes(name) || chosen.length >= MAX) return;
    chosen.push(name);
    if (!colorOf.has(name)) {
      const used = new Set([...colorOf.entries()].filter(([n]) => chosen.includes(n)).map(([, c]) => c));
      const slot = COLORS.findIndex((_, i) => !used.has(i));
      colorOf.set(name, slot);
    }
  }
  function remove(name) {
    chosen = chosen.filter((n) => n !== name);
    colorOf.delete(name);
  }

  // ---------- controls ----------
  function buildControls() {
    el.pick.hidden = el.filters.hidden = false;
    el.label.textContent = table.kind === "states" ? "States and UTs" : byDistrict() ? "Districts of" : "Series";
    el.stateBox.hidden = !byDistrict();
    if (byDistrict()) {
      el.state.replaceChildren(...table.coverage.map((c) => new Option(c.state, c.state)));
      el.state.value = shownState;
    }
    buildChips();
    el.from.replaceChildren(...table.x.map((p, i) => new Option(when(p), i)));
    el.to.replaceChildren(...table.x.map((p, i) => new Option(when(p), i)));
  }

  // One chip a row. A district table has hundreds, so it offers one state's at a time, after any
  // picked from other states.
  function buildChips() {
    const rows = !byDistrict() ? table.rows
      : [...table.rows.filter((row) => chosen.includes(row.name) && row.state !== shownState), ...table.rows.filter((row) => row.state === shownState)];
    el.chips.replaceChildren(...rows.map((row) => {
      const b = text("button", "chip pick", byDistrict() && row.state === shownState ? (row.total ? "Whole state" : short(row.name)) : row.name);
      b.type = "button";
      b.dataset.name = row.name;
      return b;
    }));
  }
  el.state.addEventListener("change", () => { shownState = el.state.value; buildChips(); syncControls(); });

  function syncControls() {
    for (const b of el.chips.children) {
      const on = chosen.includes(b.dataset.name);
      b.setAttribute("aria-pressed", on ? "true" : "false");
      b.style.setProperty("--dot", on ? COLORS[colorOf.get(b.dataset.name)] : "transparent");
      b.disabled = !on && chosen.length >= MAX;
    }
    el.note.textContent = chosen.length >= MAX ? `Up to ${MAX} at once: remove one to add another.` : byDistrict() ? `Pick up to ${MAX}, from any states.` : `Pick up to ${MAX}.`;
    for (const b of el.filters.querySelectorAll(".seg button")) b.setAttribute("aria-pressed", b.dataset.x === mode ? "true" : "false");
    el.from.value = range[0];
    el.to.value = range[1];
  }

  el.chips.addEventListener("click", (e) => {
    const b = e.target.closest("button.pick");
    if (!b || b.disabled) return;
    const name = b.dataset.name;
    if (chosen.includes(name)) remove(name); else add(name);
    draw();
  });
  el.clear.addEventListener("click", () => { chosen = []; colorOf = new Map(); draw(); });
  el.filters.addEventListener("click", (e) => {
    const b = e.target.closest(".seg button");
    if (b) { mode = b.dataset.x; draw(); }
  });
  el.from.addEventListener("change", () => { range[0] = +el.from.value; if (range[0] > range[1]) range[1] = range[0]; draw(); });
  el.to.addEventListener("change", () => { range[1] = +el.to.value; if (range[1] < range[0]) range[0] = range[1]; draw(); });

  // ---------- the numbers behind the chart ----------
  // Each chosen row becomes one or more segments (one per base year), each a list of points
  // [xIndex, value]. % change and the index never reach across a change of base.
  // States' district figures cover different years, so their index starts at the first year shown
  // that every chosen line has (or the first shown, when there is none).
  function indexYear() {
    if (byDistrict() && chosen.length) {
      for (let xi = range[0]; xi <= range[1]; xi++) if (chosen.every((n) => table.byName.get(n).values[xi] != null)) return xi;
    }
    return range[0];
  }
  function series() {
    const bases = table.bases || table.periods.map(() => "");
    const lo = range[0], hi = range[1];
    return chosen.map((name) => {
      const row = table.byName.get(name);
      const segs = new Map();
      table.periods.forEach((p, i) => {
        const xi = table.x.indexOf(p);
        if (!segs.has(bases[i])) segs.set(bases[i], []);
        segs.get(bases[i]).push([xi, row.values[i]]);
      });
      const out = [];
      for (const [base, pts] of segs) {
        let shown;
        if (mode === "change") {
          const at = new Map(pts);
          shown = pts.map(([xi, v]) => {
            const prev = at.get(xi - perYear());                 // a year before: 12 months back, or 1 year
            return [xi, v != null && prev != null && prev !== 0 ? (v / prev - 1) * 100 : null];
          });
        } else if (mode === "index") {
          const first = pts.find(([xi, v]) => xi >= indexYear() && v != null && v !== 0) || pts.find(([xi, v]) => xi >= lo && v != null && v !== 0);
          shown = pts.map(([xi, v]) => [xi, first && v != null ? (v / first[1]) * 100 : null]);
        } else shown = pts;
        out.push({ base, pts: shown.filter(([xi]) => xi >= lo && xi <= hi) });
      }
      return { name, color: COLORS[colorOf.get(name)], segs: out };
    });
  }

  function niceTicks(min, max, count) {
    if (min === max) { min -= 1; max += 1; }
    const span = max - min;
    const step0 = Math.pow(10, Math.floor(Math.log10(span / count)));
    const err = (count * step0) / span;
    const step = step0 * (err <= 0.15 ? 10 : err <= 0.35 ? 5 : err <= 0.75 ? 2 : 1);
    const start = Math.floor(min / step) * step, end = Math.ceil(max / step) * step;
    const ticks = [];
    for (let v = start; v <= end + step / 2; v += step) ticks.push(+v.toFixed(10));
    return ticks;
  }

  // ---------- drawing ----------
  function draw() {
    if (!table) return;
    syncControls();
    syncUrl();
    el.intro.hidden = true;
    el.empty.hidden = true;
    el.block.hidden = false;
    const src = index.books[table.book];
    el.title.textContent = table.title;
    const what = mode === "change" ? changeWords() : mode === "index" ? `Index, ${when(table.x[indexYear()])} = 100` : (table.unit || "Value");
    const states = byDistrict() ? chosenStates() : [];
    el.sub.textContent = byDistrict() ? `${what}${states.length ? ` · ${states.join(", ")}` : ""} · ${src.short}`
      : `${what} · ${src.short}${table.number && !table.freq ? `, Table ${table.number}` : ""}`;
    const data = series();
    drawLegend(data);
    drawChart(data);
    drawTable(data);
    const breaks = baseBreaks();
    const notes = [];
    if (breaks.length) notes.push(`The base year changes at ${breaks.map((b) => b.label).join(", ")} (dashed line); ${table.freq === "month" ? "months" : "years"} ${src.who} gives on both bases are shown on both, and the two are not joined.`);
    if (mode === "index" && breaks.length) notes.push("The index restarts at 100 on each base.");
    const marks = (table.marks || []).map((m, i) => (m ? `${table.periods[i]} ${m}` : "")).filter(Boolean);
    if (marks.length) notes.push(`Marked by the RBI: ${marks.join(", ")} (e.g. P = provisional, RE = revised estimate, BE = budget estimate).`);
    if (table.notes) notes.push("Rows of the RBI's table that are not single years (such as months, quarters or averages) are not shown.");
    if (byDistrict()) {
      const rows = chosen.map((n) => table.byName.get(n).values.slice(range[0], range[1] + 1));
      if (rows.some((v) => v.slice(Math.max(0, v.findIndex((x) => x != null)), v.findLastIndex((x) => x != null) + 1).includes(null))) notes.push("A gap in a line is a year for which no figure was found.");
      if (mode === "index" && rows.some((v) => v[indexYear() - range[0]] == null)) notes.push("These lines share no year, so a line that starts later is set to 100 in its own first year.");
    }
    el.chartNote.textContent = notes.join(" ");
    drawCoverage();
    drawFootnotes(src);
    const link = (label, href) => Object.assign(text("a", null, label), { href, target: "_blank", rel: "noopener" });
    if (byDistrict()) {
      el.source.replaceChildren(document.createTextNode(states.length ? "Sources: " : ""));
      // A yearly report is one entry with a link for each year; any other file is its own entry.
      const reports = new Map();
      for (const f of states.flatMap((st) => table.sources[st])) {
        const name = f.title.replace(/, \d{4}-\d{2}( \(revised\))?(?=,)/, "");
        if (!reports.has(name)) reports.set(name, []);
        reports.get(name).push(f);
      }
      const pages = (f) => (f.pages ? `, PDF page${f.pages.length > 1 ? "s" : ""} ${f.pages.join(", ")}` : "");
      [...reports].forEach(([name, files], i) => {
        if (i) el.source.append(document.createTextNode("; "));
        if (files.length === 1) {
          el.source.append(link(files[0].title, files[0].url), document.createTextNode(` (${files[0].years}${pages(files[0])})`));
          return;
        }
        el.source.append(document.createTextNode(`${name}: `));
        files.forEach((f, j) => el.source.append(document.createTextNode(j ? ", " : ""), link(f.years, f.url)));
      });
      if (states.length) el.source.append(document.createTextNode("."));
      return;
    }
    el.source.replaceChildren(
      document.createTextNode(`Source: ${src.publisher}, `),
      link(table.freq ? src.title : `${src.title}, Table ${table.number}`, table.source.table),
      document.createTextNode(table.freq ? `, from its open data service on ${day(table.fetched)}. About this source: ` : " (PDF). About this handbook: "),
      Object.assign(text("a", null, "catalogue entry"), { href: `./?q=${encodeURIComponent(src.title)}` }),
      document.createTextNode("."),
    );
    if (table.original) el.source.append(document.createTextNode(` Where the RBI got it: ${table.original.replace(/\.$/, "")}.`));
  }

  const day = (iso) => `${+iso.slice(8)} ${MONTHS[iso.slice(5, 7) - 1]} ${iso.slice(0, 4)}`;

  // The notes printed under the RBI's table, in its own words: they say what changed in a series
  // (a state split, a merged bank) and how to read it.
  function drawFootnotes(src) {
    const own = byDistrict() ? chosenStates().flatMap((st) => table.stateNotes[st].map((n) => `${st}: ${n}`)) : [];
    const notes = [...own, ...(table.footnotes || [])];
    el.footTitle.textContent = byDistrict() ? "Notes on these figures" : table.freq ? "Notes on this table" : "The RBI’s notes on this table";   // MoSPI's are this site's words
    el.footList.replaceChildren(...notes.map((n) => text("li", null, n)));
    el.footMore.replaceChildren();
    if (table.backNotes) {
      el.footMore.append(
        document.createTextNode("The RBI explains this table further in its "),
        Object.assign(text("a", null, "Notes on Tables"), { href: src.notes, target: "_blank", rel: "noopener" }),
        document.createTextNode(" (PDF)."),
      );
    }
    el.foot.hidden = !notes.length && !table.backNotes;
  }

  // District tables: which states are in, for which years, and how their totals compare with the RBI's.
  function drawCoverage() {
    el.cover.hidden = el.allCsv.hidden = !byDistrict();
    if (!byDistrict()) return;
    const head = document.createElement("tr");
    head.append(...["State", "Years", "Districts", "State total against the RBI’s figure"].map((h) => text("th", null, h)));
    el.coverTable.replaceChildren(document.createElement("thead"), document.createElement("tbody"));
    el.coverTable.tHead.append(head);
    for (const c of table.coverage) {
      const tr = document.createElement("tr");
      tr.append(text("th", null, c.state), text("td", null, c.years), text("td", null, String(c.districts)), text("td", null, c.rbi));
      el.coverTable.tBodies[0].append(tr);
    }
    el.coverMissing.textContent = Object.entries(table.missing || {}).map(([why, list]) => `${why}: ${list.join(", ")}.`).join(" ");
  }

  function baseBreaks() {
    if (!table.bases) return [];
    const out = [];
    for (let i = 1; i < table.periods.length; i++) {
      if (table.bases[i] !== table.bases[i - 1]) out.push({ x: table.x.indexOf(table.periods[i]), base: table.bases[i], label: `${when(table.periods[i])} (base ${table.bases[i - 1] || "earlier"} → ${table.bases[i]})` });
    }
    return out.filter((b) => b.x >= range[0] && b.x <= range[1]);
  }

  function drawLegend(data) {
    el.legend.replaceChildren();
    el.legend.hidden = data.length < 2;
    for (const d of data) {
      const item = text("span", "key");
      const sw = text("span", "key-line");
      sw.style.background = d.color;
      item.append(sw, document.createTextNode(shown(d.name)));
      el.legend.append(item);
    }
  }

  let geom = null;
  function drawChart(data) {
    const svg = el.svg;
    svg.replaceChildren();
    el.tip.hidden = true;
    const W = el.wrap.clientWidth || 800;
    const H = W < 560 ? 280 : 380;
    const n = range[1] - range[0] + 1;
    const vals = data.flatMap((d) => d.segs.flatMap((sg) => sg.pts.map(([, v]) => v))).filter((v) => v != null && isFinite(v));
    if (!data.length || !vals.length) {
      svg.setAttribute("viewBox", `0 0 ${W} 120`);
      svg.setAttribute("height", 120);
      svg.append(s("text", { x: W / 2, y: 64, "text-anchor": "middle", class: "axis-label" },
        data.length ? "No figures for these choices. Try other years or another view." : "Pick one or more above to draw the chart."));
      geom = null;
      return;
    }
    let min = Math.min(...vals), max = Math.max(...vals);
    if (mode === "value" && min > 0 && min / max < 0.5) min = 0;    // start at zero unless the range is narrow
    if (mode === "change") { min = Math.min(min, 0); max = Math.max(max, 0); }
    const ticks = niceTicks(min, max, H < 300 ? 4 : 6);
    const y0 = ticks[0], y1 = ticks[ticks.length - 1];
    const labelW = Math.max(...ticks.map((t) => fmt(t).length)) * 7 + 10;
    const direct = data.length <= 4 && W >= 560;
    const LABEL_MAX = 24;
    const cut = (name) => { const n = shown(name); return n.length > LABEL_MAX ? n.slice(0, LABEL_MAX - 1) + "…" : n; };
    const m = { l: labelW, r: direct ? Math.min(200, 30 + 7 * Math.max(...data.map((d) => cut(d.name).length))) : 14, t: 12, b: 30 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const X = (xi) => m.l + (n === 1 ? iw / 2 : ((xi - range[0]) / (n - 1)) * iw);
    const Y = (v) => m.t + ih - ((v - y0) / (y1 - y0)) * ih;
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("height", H);

    const grid = s("g", { class: "grid" });
    for (const t of ticks) {
      grid.append(s("line", { x1: m.l, x2: W - m.r, y1: Y(t), y2: Y(t), class: t === 0 && y0 < 0 ? "zero" : "" }));
      grid.append(s("text", { x: m.l - 8, y: Y(t) + 4, "text-anchor": "end", class: "axis-label" }, fmt(t)));
    }
    svg.append(grid);
    // Year or month labels: as many as fit, a whole number of years apart where months are many.
    let every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(iw / 72))));
    if (table.freq === "month" && every > 3) every = every <= 6 ? 6 : Math.ceil(every / 12) * 12;
    const xa = s("g", { class: "x-axis" });
    for (let xi = range[0]; xi <= range[1]; xi++) {
      if ((xi - range[0]) % every && xi !== range[1]) continue;
      if (xi !== range[1] && range[1] - xi < every && (range[1] - range[0]) % every) continue;
      const label = when(table.x[xi]);
      const over = X(xi) + label.length * 3.7 > W;            // would run off the right edge
      xa.append(s("text", { x: over ? W : X(xi), y: H - 10, "text-anchor": over ? "end" : "middle", class: "axis-label" }, label));
    }
    svg.append(xa);
    // Base-year changes: a dashed line each, labels stepped down when two are close together.
    let lastX = -Infinity, step = 0;
    for (const b of baseBreaks()) {
      const x = X(b.x);
      step = x - lastX < 120 ? step + 1 : 0;
      lastX = x;
      svg.append(s("line", { x1: x, x2: x, y1: m.t, y2: m.t + ih, class: "ref" }));
      const label = `Base ${b.base}`;
      const left = x + 4 + label.length * 7.5 > W;            // no room on the right: write it on the left
      svg.append(s("text", { x: left ? x - 4 : x + 4, y: m.t + 12 + step * 15, "text-anchor": left ? "end" : "start", class: "axis-label ref-label" }, label));
    }

    // Lines, broken where a value is missing or the base changes.
    const lines = s("g", { class: "lines" });
    for (const d of data) {
      for (const sg of d.segs) {
        let path = "", run = [];
        const flush = () => {
          if (run.length === 1) lines.append(s("circle", { cx: X(run[0][0]), cy: Y(run[0][1]), r: 4, fill: d.color, class: "dot" }));
          run = [];
        };
        let prevX = null;
        for (const [xi, v] of sg.pts) {
          if (v == null || !isFinite(v) || (prevX != null && xi !== prevX + 1)) { flush(); }
          if (v != null && isFinite(v)) {
            path += `${run.length ? "L" : "M"}${X(xi).toFixed(1)},${Y(v).toFixed(1)}`;
            run.push([xi, v]);
          }
          prevX = xi;
        }
        flush();
        if (path) lines.insertBefore(s("path", { d: path, stroke: d.color, class: "line" }), lines.firstChild);
      }
    }
    svg.append(lines);

    // Direct labels at the line ends (up to 4 series), unless they would collide.
    if (direct) {
      const ends = data.map((d) => {
        const pts = d.segs.flatMap((sg) => sg.pts).filter(([, v]) => v != null && isFinite(v));
        const last = pts.reduce((a, p) => (!a || p[0] >= a[0] ? p : a), null);
        return last && { d, x: X(last[0]), y: Y(last[1]) };
      }).filter(Boolean).sort((a, b) => a.y - b.y);
      const clear = ends.every((e, i) => i === 0 || e.y - ends[i - 1].y >= 14);
      if (clear) {
        for (const e of ends) {
          const g = s("g", { class: "end-label" });
          g.append(s("line", { x1: W - m.r + 6, x2: W - m.r + 18, y1: e.y, y2: e.y, stroke: e.d.color }));
          g.append(s("text", { x: W - m.r + 22, y: e.y + 4 }, cut(e.d.name)));
          svg.append(g);
        }
        el.legend.hidden = true;
      }
    }

    const cross = s("line", { class: "cross", y1: m.t, y2: m.t + ih, x1: -10, x2: -10 });
    svg.append(cross);
    const hit = s("rect", { x: m.l, y: m.t, width: Math.max(1, iw), height: ih, class: "hit" });
    svg.append(hit);
    geom = { X, Y, m, iw, ih, n, data, cross, W };
    if (hover >= 0) showTip(hover);
  }

  function showTip(xi) {
    if (!geom) return;
    hover = xi;
    const { X, data, cross, W } = geom;
    const x = X(xi);
    cross.setAttribute("x1", x);
    cross.setAttribute("x2", x);
    el.tip.replaceChildren(text("div", "tip-head", when(table.x[xi])));
    const rows = [];
    for (const d of data) {
      for (const sg of d.segs) {
        const p = sg.pts.find(([px]) => px === xi);
        if (p) rows.push({ d, v: p[1], base: sg.base });
      }
    }
    rows.sort((a, b) => (b.v ?? -Infinity) - (a.v ?? -Infinity));
    for (const r of rows) {
      const line = text("div", "tip-row");
      const k = text("span", "key-line");
      k.style.background = r.d.color;
      line.append(k, text("strong", null, fmt(r.v)), text("span", "muted", shown(r.d.name) + (r.base && table.bases && new Set(table.bases).size > 1 ? ` (base ${r.base})` : "")));
      el.tip.append(line);
    }
    el.tip.hidden = false;
    const tw = el.tip.offsetWidth;
    const scale = el.wrap.clientWidth / W;
    let left = x * scale + 14;
    if (left + tw > el.wrap.clientWidth) left = x * scale - tw - 14;
    el.tip.style.left = `${Math.max(0, left)}px`;
  }
  function hideTip() {
    hover = -1;
    el.tip.hidden = true;
    if (geom) { geom.cross.setAttribute("x1", -10); geom.cross.setAttribute("x2", -10); }
  }
  el.svg.addEventListener("pointermove", (e) => {
    if (!geom) return;
    const box = el.svg.getBoundingClientRect();
    const x = ((e.clientX - box.left) / box.width) * geom.W;
    const t = geom.n === 1 ? 0 : Math.round(((x - geom.m.l) / geom.iw) * (geom.n - 1));
    showTip(range[0] + Math.max(0, Math.min(geom.n - 1, t)));
  });
  el.svg.addEventListener("pointerleave", hideTip);
  el.svg.addEventListener("blur", hideTip);
  el.svg.addEventListener("keydown", (e) => {
    if (!geom) return;
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      e.preventDefault();
      const cur = hover < 0 ? (e.key === "ArrowRight" ? range[0] - 1 : range[1] + 1) : hover;
      showTip(Math.max(range[0], Math.min(range[1], cur + (e.key === "ArrowRight" ? 1 : -1))));
    } else if (e.key === "Escape") hideTip();
  });
  let resizeTimer;
  window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => table && drawChart(series()), 120); });

  // ---------- the table view and CSV ----------
  function columns() {
    // One column per period and base in range (a period on two bases gets two columns).
    const bases = table.bases || table.periods.map(() => "");
    const twoBases = new Set(bases).size > 1;
    const cols = [];
    table.periods.forEach((p, i) => {
      const xi = table.x.indexOf(p);
      if (xi >= range[0] && xi <= range[1]) cols.push({ p, base: bases[i], xi, label: twoBases && bases[i] ? `${when(p)} (base ${bases[i]})` : when(p) });
    });
    return cols;
  }
  function valueAt(d, col) {
    const sg = d.segs.find((g) => g.base === col.base);
    const p = sg && sg.pts.find(([xi]) => xi === col.xi);
    return p ? p[1] : null;
  }
  function drawTable(data) {
    const cols = columns();
    const thead = document.createElement("thead");
    const hr = document.createElement("tr");
    hr.append(text("th", null, table.kind === "states" ? "State / UT" : byDistrict() ? "District" : "Series"), ...cols.map((c) => text("th", null, c.label)));
    thead.append(hr);
    const tbody = document.createElement("tbody");
    for (const d of data) {
      const tr = document.createElement("tr");
      tr.append(text("th", null, d.name), ...cols.map((c) => text("td", null, fmt(valueAt(d, c)))));
      tbody.append(tr);
    }
    el.numbers.replaceChildren(thead, tbody);
  }

  el.csv.addEventListener("click", () => {
    const data = series();
    const cols = columns();
    const src = index.books[table.book];
    const q = (v) => (/[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
    const what = mode === "change" ? changeWords() : mode === "index" ? `index (${when(table.x[indexYear()])} = 100)` : table.unit;
    const lines = [
      [table.kind === "states" ? "State/UT" : byDistrict() ? "District" : "Series", ...cols.map((c) => c.label)].map(q).join(","),
      ...data.map((d) => [d.name, ...cols.map((c) => { const v = valueAt(d, c); return v == null || !isFinite(v) ? "" : String(+v.toFixed(4)); })].map(q).join(",")),
      "",
      q(`${table.title}; ${what}`),
      ...(byDistrict() ? chosenStates().flatMap((st) => [...table.sources[st].map((f) => q(`Source (${st}, ${f.years}): ${f.title}: ${f.url}`)), ...table.stateNotes[st].map((n) => q(`Note (${st}): ${n}`))])
        : [q(`Source: ${src.publisher}, ${src.title}${table.freq ? `, downloaded ${day(table.fetched)}` : `, Table ${table.number}`}: ${table.source.table}`)]),
      ...(table.original ? [q(`Where the RBI got it: ${table.original}`)] : []),
      ...(table.footnotes || []).map((n) => q(`${table.freq || byDistrict() ? "Note" : "RBI note"}: ${n}`)),
      q(`${table.freq ? "Downloaded from MoSPI's data service" : byDistrict() ? "Read from the states' own files" : "Read from the RBI's PDF"} by India Data Finder (${location.origin}${location.pathname}); check against the original before citing.`),
    ];
    const blob = new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `${table.id}-${mode}.csv` });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });

  el.copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(location.href);
      el.copied.textContent = "Link copied.";
    } catch {
      el.copied.textContent = "Copy the address from the address bar.";
    }
    setTimeout(() => (el.copied.textContent = ""), 2500);
  });

  // ---------- address bar ----------
  function syncUrl() {
    const p = new URLSearchParams();
    if (table) {
      p.set("t", table.id);
      if (chosen.length) p.set("s", chosen.join("|"));
      if (mode !== "value") p.set("x", mode);
      if (range[0] !== 0) p.set("from", table.x[range[0]]);
      if (range[1] !== table.x.length - 1) p.set("to", table.x[range[1]]);
    }
    const qs = p.toString();
    history.replaceState(null, "", qs ? `?${qs}` : location.pathname);
  }

  function showEmpty(msg) {
    el.block.hidden = true;
    el.empty.hidden = false;
    el.empty.replaceChildren(text("p", null, msg));
  }

  // ---------- start ----------
  fetch(`data/compare/index.json?v=${VERSION}`)
    .then((r) => r.json())
    .then((data) => {
      index = data;
      const count = (book) => index.tables.filter((t) => t.book === book).length;
      el.counts.textContent = `${index.tables.length} tables so far: ${count("states")} from the RBI's Handbook of Statistics on Indian States, ${count("economy")} from its Handbook of Statistics on the Indian Economy, ${count("mospi")} monthly price tables from the statistics ministry (MoSPI) and ${count("districts")} on district income, merged from the publications of ${index.books.districts.states} states and Puducherry.`;
      const p = new URLSearchParams(location.search);
      const t = p.get("t");
      if (t && index.tables.some((x) => x.id === t)) {
        choose(t, { s: (p.get("s") || "").split("|").filter(Boolean), x: p.get("x"), from: p.get("from"), to: p.get("to") });
      } else if (index.tables.length) {
        // Nothing chosen yet: open on per capita state income if it is there, else the first table.
        const first = index.tables.find((x) => x.book === "states" && /per capita net state domestic product/i.test(x.title))
          || index.tables.find((x) => x.book === "states") || index.tables[0];
        choose(first.id);
      }
    })
    .catch(() => showEmpty("The list of tables could not be loaded. Reload the page to try again."));
})();
