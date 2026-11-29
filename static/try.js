// Kalis "Try it" page (ADR 0036): the visitor sizes a dead zone, the server runs both pipelines, this draws the answer.
(() => {
  "use strict";
  const body = document.body;
  if (body.dataset.page !== "try") return;
  const T = JSON.parse(body.dataset.i18n || "{}");
  const lang = body.dataset.lang || "en";
  const t = (key, vars) => (T[key] || key).replace(/\{(\w+)\}/g, (_, k) => (vars && k in vars ? vars[k] : ""));
  const $ = (sel, root = document) => root.querySelector(sel);
  const form = $("[data-try]");
  const range = form.elements.outage_s;
  const flags = ["dups", "jump", "shuffle"];
  const head = $("[data-head]");
  let tz = "UTC";
  const clock = (ms) => new Intl.DateTimeFormat(lang === "ms" ? "ms-MY" : "en-GB",
    { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false, timeZone: tz }).format(new Date(ms));
  const dur = (s) => (s === 0 ? t("try.none") : s % 60 ? t("try.min_sec", { m: Math.floor(s / 60), s: s % 60 }) : t("try.minutes", { n: s / 60 }));
  const node = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };

  const q = new URLSearchParams(location.search);
  if (q.has("outage_s") && !Number.isNaN(+q.get("outage_s"))) range.value = q.get("outage_s");
  for (const f of flags) form.elements[f].checked = q.get(f) === "1";

  const query = () => {
    const p = new URLSearchParams({ outage_s: range.value });
    for (const f of flags) p.set(f, form.elements[f].checked ? "1" : "0");
    return p;
  };
  let ctrl = null;
  let timer = 0;
  function go() {
    if (ctrl) ctrl.abort();
    ctrl = new AbortController();
    const p = query();
    try { history.replaceState(null, "", `/try?${p}&lang=${lang}`); } catch (_) { /* sandboxed frame */ }
    body.classList.add("try-busy");
    fetch(`/api/try?${p}`, { signal: ctrl.signal, headers: { Accept: "application/json" } })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((d) => { body.classList.remove("try-busy"); draw(d); })
      .catch((e) => {
        if (e.name === "AbortError") return;
        body.classList.remove("try-busy");
        head.textContent = t("try.error");
      });
  }
  function changed() {
    $("[data-dur]").textContent = dur(+range.value);
    clearTimeout(timer);
    timer = setTimeout(go, 150);
  }
  form.addEventListener("input", changed);
  form.addEventListener("submit", (e) => { e.preventDefault(); go(); });

  // ---- what really happened: phases, dead zone, backlog, real events --------------------------------------------
  function strip(d) {
    const box = $("[data-strip]");
    const legend = $("[data-legend]");
    box.textContent = "";
    legend.textContent = "";
    const span = d.end_ms - d.start_ms || 1;
    const at = (ms) => Math.max(0, Math.min(100, ((ms - d.start_ms) / span) * 100));
    const bar = (cls, from, to) => {
      const b = node("span", `strip-${cls}`);
      b.style.left = `${at(from)}%`;
      b.style.width = `${Math.max(0.6, at(to) - at(from))}%`;
      box.append(b);
    };
    const item = (cls, text) => {
      const li = node("li");
      li.append(node("span", `key strip-key-${cls}`), node("span", null, text));
      legend.append(li);
    };
    bar("drive", d.start_ms, d.trip.arrive);
    bar("park", d.trip.arrive, d.trip.leave);
    bar("drive", d.trip.leave, d.trip.end);
    item("park", t("try.leg_park", { from: clock(d.trip.arrive), to: clock(d.trip.leave) }));
    if (d.outage) {
      bar("gap", d.outage.from, d.outage.to);
      bar("flush", d.outage.flush_from, d.outage.flush_to);
      item("gap", t("try.leg_gap", { from: clock(d.outage.from), to: clock(d.outage.to) }));
      item("flush", t("try.leg_flush", { n: d.records.backlog + d.records.duplicates, from: clock(d.outage.flush_from), to: clock(d.outage.flush_to) }));
    }
    for (const e of d.truth) {
      const m = node("span", `strip-mark strip-${e.type.toLowerCase()}`);
      m.style.left = `${at(e.ts_event)}%`;
      box.append(m);
      item(e.type.toLowerCase(), t(`try.leg_${e.type.toLowerCase()}`, { time: clock(e.ts_event) }));
    }
  }

  // ---- what each pipeline told the dispatcher -------------------------------------------------------------------
  const label = (a, d) => t("event.label", { device: d.device, verb: t(a.type === "ENTER" ? "event.verb_enter" : "event.verb_exit"), fence: d.site.name });
  function column(name, side, d) {
    const col = $(`[data-col="${name}"]`);
    for (const k of ["false", "withdrawn"]) {
      const dd = $(`[data-s="${k}"]`, col);
      if (dd) dd.textContent = side[k];
    }
    $('[data-s="missed"]', col).textContent = side.missed.length;
    col.classList.toggle("bad", side.false > 0 || side.missed.length > 0);
    const rows = side.alerts.map((a) => {
      const li = node("li", `v-${a.verdict}`);
      li.append(node("span", "what", label(a, d)));
      const when = [t("try.happened", { time: clock(a.ts_event) })];
      if (name === "naive") when.push(t("try.shown", { time: clock(a.steps[0].ts_shown) }));
      else for (const s of a.steps) when.push(`${t(`status.${s.status}`)} ${clock(s.ts_shown)}`);
      li.append(node("span", "when", when.join(" · ")), node("span", `tag tag-v-${a.verdict}`, t(`try.v_${a.verdict}`)));
      return li;
    });
    for (const m of side.missed) {
      const li = node("li", "v-missed");
      li.append(node("span", "what", label(m, d)), node("span", "when", t("try.happened", { time: clock(m.ts_event) })),
        node("span", "tag tag-v-missed", t("try.v_missed")));
      rows.push(li);
    }
    const log = $("[data-log]", col);
    const more = $("[data-more]", col);
    const show = (n) => { log.textContent = ""; log.append(...rows.slice(0, n)); more.hidden = rows.length <= n; };
    show(d.rows_visible);
    more.textContent = t("try.more", { n: rows.length });
    more.onclick = () => show(rows.length);
  }

  function draw(d) {
    tz = d.tz || tz;
    strip(d);
    column("naive", d.naive, d);
    column("kalis", d.kalis, d);
    const n = d.naive, k = d.kalis;
    if (k.false === 0 && k.missed.length === 0 && (n.false > 0 || n.missed.length > 0)) head.textContent = t("try.head_win", { n: n.false + n.missed.length });
    else if (n.false === 0 && n.missed.length === 0 && k.false === 0 && k.missed.length === 0) head.textContent = t("try.head_tie");
    else head.textContent = t("try.head_both", { n: n.false + n.missed.length, k: k.false + k.missed.length });
    $("[data-rule]").textContent = t("try.rule", { tol: d.rules.match_tolerance_s, fin: d.rules.finality_s });
  }

  changed();
})();
