/* India Data Finder.
   Type a topic -> see the national datasets about it, then the state-level sources.
   Name a state (or pick one) -> see that state's own sources first, then the national datasets
   that give figures for each state.
   Everything is static: data/catalogue.json (built from catalogue/*.yaml by pipeline/build.py)
   holds the datasets, the topic words and the licence texts. Search runs in the browser.
   The search, access filter and state live in the URL (?q=health&state=Kerala&access=free)
   so a search can be shared as a link. */
(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const el = {
    form: $("#search-form"), q: $("#q"), clear: $("#clear"), state: $("#state"), chips: $("#access-chips"),
    tryRow: $("#try"), intro: $("#intro"), introCounts: $("#intro-counts"), summary: $("#summary"),
    national: $("#national"), nationalList: $("#national-list"), nationalCount: $("#national-count"),
    statewise: $("#statewise"), stateList: $("#state-list"), stateCount: $("#state-count"), stateNote: $("#state-note"),
    empty: $("#empty"),
  };
  const VERSION = document.querySelector('meta[name="version"]')?.content;
  const SUGGEST = ["health", "agriculture", "employment", "education", "prices", "consumption",
    "nutrition", "industry", "public finance", "Kerala"];
  // Words that say nothing about the topic ("data on health in India").
  const STOP = new Set(["a", "an", "and", "about", "by", "data", "dataset", "datasets", "for", "from",
    "in", "india", "indian", "indias", "of", "on", "or", "statistics", "the", "to", "with", "level", "wise"]);

  let cat = null;
  let topicTerms = [];      // [{topic, term}] every word or phrase that finds a topic
  let stateNames = [];      // [{name, key}] states and UTs, longest name first
  const access = new Set(); // access types shown

  const norm = (s) => String(s).toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
    .replace(/&/g, " and ").replace(/[^a-z0-9]+/g, " ").trim();
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const has = (text, word) => (" " + text + " ").includes(" " + word);   // word, or the start of one

  // ---------- search ----------
  function parse(raw) {
    let q = " " + norm(raw) + " ";
    let state = "";
    for (const s of stateNames) {
      if (q.includes(" " + s.key + " ")) { state = s.name; q = q.replace(" " + s.key + " ", " "); break; }
    }
    q = q.trim();
    const topics = new Set();
    let rest = " " + q + " ";
    // Whole words and phrases first ("public finance", "cost of living")...
    for (const { topic, term } of topicTerms) {
      if (rest.includes(" " + term + " ")) { topics.add(topic); rest = rest.replace(" " + term + " ", " "); }
    }
    const words = q.split(" ").filter((w) => w && !STOP.has(w));
    // ...then a word still being typed ("agri") or a plural ("crops") finds a topic by its start.
    const loose = rest.trim().split(" ").filter((w) => w.length >= 3 && !STOP.has(w));
    for (const w of loose) {
      for (const { topic, term } of topicTerms) if (has(term, w) || has(w, term)) topics.add(topic);
    }
    return { state, topics, words };
  }

  function score(d, p) {
    let s = 0;
    d.topics.forEach((t, i) => { if (p.topics.has(t)) s += i === 0 ? 14 : 10; });
    for (const w of p.words) {
      let hit = 0;
      if (has(d._name, w)) hit = Math.max(hit, 6);
      if (has(d._keywords, w)) hit = Math.max(hit, 6);
      if (has(d._publisher, w)) hit = Math.max(hit, 3);
      if (has(d._covers, w)) hit = Math.max(hit, 2);
      if (!hit && !d.topics.some((t) => p.topics.has(t) && topicMatchesWord(t, w))) return 0;   // every word must count
      s += hit;
    }
    return s && d.featured ? s + 5 : s;   // flagship sources first among equals
  }
  function topicMatchesWord(topic, w) {
    return topicTerms.some((x) => x.topic === topic && (x.term === w || has(x.term, w) || has(w, x.term) || x.term.split(" ").includes(w)));
  }

  function search(raw, chosenState) {
    const p = parse(raw);
    const state = chosenState || p.state;
    const all = raw.trim() === "*";
    const topical = p.words.length > 0 || all;
    const pick = (d) => (all ? 1 : score(d, p));
    const best = (list) => list.map((d) => [d, pick(d)]).filter(([, s]) => s > 0)
      .sort((a, b) => b[1] - a[1] || a[0].name.localeCompare(b[0].name)).map(([d]) => d);
    const nationalAll = cat.datasets.filter((d) => d.level === "national");
    let fallback = false;
    // Searching for a state (typed, or picked in the State menu) shows that state's own sources
    // first, then the national datasets that give figures for each state.
    if (state) {
      const own = cat.datasets.filter((d) => d.level === "state" && d.state === state);
      const withStates = nationalAll.filter((d) => (d.breakdowns || []).includes("state"));
      if (!p.words.length) {
        // A state on its own: all of its sources, then every national dataset with state
        // figures, flagship sources first.
        const national = withStates.slice().sort((a, b) => (b.featured ? 1 : 0) - (a.featured ? 1 : 0) || a.name.localeCompare(b.name));
        return { p, state, national, states: own, topical: false, fallback };
      }
      // With a topic too, the state's sources that cover it, best first; if none do, all of the
      // state's sources, so its own section is never empty.
      const scored = best(own);
      fallback = !scored.length;
      return { p, state, national: best(withStates), states: fallback ? own : scored, topical: true, fallback };
    }
    const national = topical ? best(nationalAll) : [];
    // Across all states: the sources that cover the topic, grouped by state in alphabetical order.
    const states = topical ? cat.datasets.filter((d) => d.level === "state").map((d) => [d, pick(d)])
      .filter(([, s]) => s > 0).sort((a, b) => a[0].state.localeCompare(b[0].state) || b[1] - a[1]).map(([d]) => d) : [];
    return { p, state, national, states, topical, fallback };
  }

  // ---------- rendering ----------
  function highlight(text, p) {
    let out = esc(text);
    const words = [...p.words].filter((w) => w.length >= 3).sort((a, b) => b.length - a.length);
    for (const w of words) {
      out = out.replace(new RegExp(`(^|[^\\w&;])(${w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\w*)`, "gi"), "$1<mark>$2</mark>");
    }
    return out;
  }
  const badge = (d) => `<span class="badge a-${d.access}">${esc(cat.access[d.access])}</span>`;
  const levelText = (d) => {
    const base = d.level === "national" ? "National (all India)" : `State: ${d.state}`;
    return d.breakdowns?.length ? `${base}; also by ${d.breakdowns.join(", ")}` : base;
  };
  const linkIcon = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>';

  function facts(d) {
    const access = esc(cat.access[d.access]) + (d.access_note ? `. ${esc(d.access_note)}` : "");
    return `<dl class="facts">
      <div><dt>Geographic level</dt><dd>${esc(levelText(d))}</dd></div>
      <div><dt>Years</dt><dd>${esc(d.years)}</dd></div>
      <div><dt>Updates</dt><dd>${esc(d.updates)}</dd></div>
      <div class="wide"><dt>Access</dt><dd>${access}</dd></div>
      <div class="wide"><dt>Licence</dt><dd>${esc(cat.licenses[d.license])}</dd></div>
    </dl>
    <div class="ds-foot">
      <span class="url">${esc(d.url)}</span>
      <a class="btn" href="${esc(d.url)}" target="_blank" rel="noopener">Official source ${linkIcon}</a>
    </div>`;
  }

  function nationalCard(d, p) {
    return `<li class="ds" id="d-${esc(d.id)}">
      <div class="ds-head">
        <h3><a href="${esc(d.url)}" target="_blank" rel="noopener">${highlight(d.name, p)}</a></h3>
        ${badge(d)}
      </div>
      <p class="publisher">${esc(d.publisher)}</p>
      <p class="covers">${highlight(d.covers, p)}</p>
      ${facts(d)}
    </li>`;
  }

  function stateRow(d, p, open) {
    return `<li class="ds" id="d-${esc(d.id)}"><details${open ? " open" : ""}>
      <summary><span class="state-tag">${esc(d.state)}</span><span class="row-name">${highlight(d.name, p)}</span>${badge(d)}</summary>
      <div class="row-body">
        <p class="publisher">${esc(d.publisher)}</p>
        <p class="covers">${highlight(d.covers, p)}</p>
        ${facts(d)}
      </div>
    </details></li>`;
  }

  function render() {
    const raw = el.q.value;
    el.clear.hidden = !raw;
    const r = search(raw, el.state.value);
    const shown = (list) => list.filter((d) => access.has(d.access));
    const nat = shown(r.national), sts = shown(r.states);
    const hiddenCount = r.national.length + r.states.length - nat.length - sts.length;
    const searching = r.topical || r.state;

    el.intro.hidden = !!searching;
    el.summary.hidden = !searching;
    el.national.hidden = !(r.topical || r.state);
    el.statewise.hidden = !(r.topical || r.state);
    el.empty.hidden = true;

    if (!searching) { syncUrl(); return; }

    // With a state, its own sources come first; otherwise the national datasets do.
    const [first, second] = r.state ? [el.statewise, el.national] : [el.national, el.statewise];
    if (first.nextElementSibling !== second) first.after(second);

    const all = raw.trim() === "*";
    const topic = r.p.words.join(" ");
    const what = all ? "the whole catalogue" : `“${esc(r.state ? topic : raw.trim())}”`;
    const sources = (n) => `<strong>${n}</strong> state-level source${n === 1 ? "" : "s"}`;
    const datasets = (n) => `<strong>${n}</strong> national dataset${n === 1 ? "" : "s"}`;
    const hiddenNote = hiddenCount ? ` <span class="muted">${hiddenCount} more hidden by the access filter.</span>` : "";
    if (r.state) {
      const st = esc(r.state);
      el.summary.innerHTML = (topic ? `Results for ${what} in ${st}: ` : `${st}: `) +
        `${sources(sts.length)} from ${st} itself, then ${datasets(nat.length)} with figures for ${st}.` + hiddenNote;
      el.national.querySelector(".group-title").textContent = `National datasets with figures for ${r.state}`;
    } else {
      el.summary.innerHTML = `${all ? "The whole catalogue" : `Results for ${what}`}: ${datasets(nat.length)} and ${sources(sts.length)}.` + hiddenNote;
      el.national.querySelector(".group-title").textContent = "National datasets";
    }

    el.nationalCount.textContent = `${nat.length}`;
    el.nationalList.innerHTML = nat.map((d) => nationalCard(d, r.p)).join("");
    if (!nat.length) {
      el.nationalList.innerHTML = `<li class="muted">No national dataset matches${hiddenCount ? " with these access types" : ""}.</li>`;
    }

    el.stateCount.textContent = `${sts.length}`;
    el.stateList.innerHTML = sts.map((d) => stateRow(d, r.p, !!r.state && sts.length <= 3)).join("");
    el.stateNote.textContent = r.state
      ? (r.fallback ? `None of ${r.state}'s own sources is listed under “${topic}”, so all of them are shown.` : "")
      : (sts.length ? "Each state's statistics office and Economic Survey. Click a row for details, or pick a state above." : "");
    if (!sts.length) {
      el.stateList.innerHTML = r.state
        ? `<li class="muted">No ${esc(r.state)} source has these access types.</li>`
        : `<li class="muted">No state-level source matches. Most national datasets above give figures for each state.</li>`;
    }

    if (!r.state && r.topical && !nat.length && !sts.length) {
      el.national.hidden = el.statewise.hidden = true;
      el.empty.hidden = false;
      el.empty.innerHTML = `<p>Nothing matches ${what}${hiddenCount ? " with these access types" : ""}. Try a broader topic:</p>` +
        SUGGEST.slice(0, 7).map((s) => `<button type="button" data-q="${esc(s)}">${esc(s)}</button>`).join("");
    }
    syncUrl();
  }

  // ---------- controls and URL ----------
  function syncUrl() {
    const u = new URL(location.href);
    const set = (k, v) => (v ? u.searchParams.set(k, v) : u.searchParams.delete(k));
    set("q", el.q.value.trim());
    set("state", el.state.value);
    set("access", access.size === Object.keys(cat.access).length ? "" : [...access].join(","));
    if (u.href !== location.href) history.replaceState(null, "", u);
  }

  function setQuery(q) { el.q.value = q; render(); el.q.focus(); }

  function initControls() {
    for (const [key, label] of Object.entries(cat.access)) {
      const b = document.createElement("button");
      b.type = "button"; b.className = `chip a-${key}`; b.dataset.access = key; b.textContent = label;
      b.setAttribute("aria-pressed", String(access.has(key)));
      b.addEventListener("click", () => {
        if (access.has(key)) access.delete(key); else access.add(key);
        if (!access.size) Object.keys(cat.access).forEach((k) => access.add(k));   // never hide everything
        el.chips.querySelectorAll(".chip").forEach((c) => c.setAttribute("aria-pressed", String(access.has(c.dataset.access))));
        render();
      });
      el.chips.append(b);
    }
    const group = (label, names) => {
      const g = document.createElement("optgroup"); g.label = label;
      for (const n of names) { const o = document.createElement("option"); o.value = o.textContent = n; g.append(o); }
      el.state.append(g);
    };
    group("States", cat.states);
    group("Union territories", cat.union_territories);

    el.tryRow.innerHTML = "Try: " + SUGGEST.map((s) => `<button type="button" data-q="${esc(s)}">${esc(s)}</button>`).join("") +
      ` <button type="button" class="browse" data-q="*">Browse all</button>`;
    document.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-q]");
      if (b) setQuery(b.dataset.q);
    });
    let timer;
    el.q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(render, 120); });
    el.form.addEventListener("submit", (e) => { e.preventDefault(); clearTimeout(timer); render(); });
    el.clear.addEventListener("click", () => setQuery(""));
    el.state.addEventListener("change", render);
    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && document.activeElement !== el.q && !/input|select|textarea/i.test(document.activeElement.tagName)) {
        e.preventDefault(); el.q.focus();
      }
    });
  }

  async function init() {
    const res = await fetch(`data/catalogue.json${VERSION ? `?v=${VERSION}` : ""}`);
    cat = await res.json();
    for (const d of cat.datasets) {
      d._name = norm(d.name); d._publisher = norm(d.publisher); d._covers = norm(d.covers);
      d._keywords = norm((d.keywords || []).join(" ") + " " + (d.state || ""));
    }
    for (const [topic, terms] of Object.entries(cat.topics)) {
      for (const t of new Set([topic, ...terms].map(norm))) topicTerms.push({ topic, term: t });
    }
    topicTerms.sort((a, b) => b.term.length - a.term.length);
    stateNames = [...cat.states, ...cat.union_territories].map((name) => ({ name, key: norm(name) }))
      .sort((a, b) => b.key.length - a.key.length);

    const params = new URLSearchParams(location.search);
    const wanted = (params.get("access") || "").split(",").filter((a) => a in cat.access);
    (wanted.length ? wanted : Object.keys(cat.access)).forEach((a) => access.add(a));
    initControls();
    el.q.value = params.get("q") || "";
    const st = params.get("state");
    if (st && [...cat.states, ...cat.union_territories].includes(st)) el.state.value = st;

    const n = cat.datasets.filter((d) => d.level === "national").length;
    el.introCounts.textContent = `${n} national datasets and ${cat.datasets.length - n} state-level sources, covering all 28 states and 8 union territories.`;
    render();
  }

  init().catch((err) => {
    el.intro.innerHTML = `<h1>Something went wrong</h1><p>The dataset list did not load (${esc(err.message)}). Please reload the page.</p>`;
  });
})();
