// Kalis dashboard: one script for the four pages. Text comes from data-i18n (config/i18n); numbers from /api/*.
(() => {
  "use strict";
  const body = document.body;
  const T = JSON.parse(body.dataset.i18n || "{}");
  const page = body.dataset.page;
  const lang = body.dataset.lang || "en";
  const NS = "http://www.w3.org/2000/svg";
  const t = (key, vars) => (T[key] || key).replace(/\{(\w+)\}/g, (_, k) => (vars && k in vars ? vars[k] : ""));
  const $ = (sel, root = document) => root.querySelector(sel);
  const el = (name, attrs = {}, parent) => {
    const node = document.createElementNS(NS, name);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (parent) parent.appendChild(node);
    return node;
  };
  const getJSON = (url) => fetch(url, { headers: { Accept: "application/json" } }).then((r) => (r.ok ? r.json() : null));
  let tz = "UTC";
  const num = new Intl.NumberFormat(lang === "ms" ? "ms-MY" : "en-GB");
  const clock = (ms) => (ms == null ? "" : new Intl.DateTimeFormat(lang === "ms" ? "ms-MY" : "en-GB",
    { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false, timeZone: tz }).format(new Date(ms)));

  for (const a of document.querySelectorAll("[data-nav]")) {
    if (a.dataset.nav === page) a.setAttribute("aria-current", "page");
  }
  const kinetic = $(".kinetic");
  if (kinetic) {
    const words = kinetic.textContent.trim().split(/\s+/);
    kinetic.textContent = "";
    words.forEach((w, i) => {
      const s = document.createElement("span");
      s.className = "w";
      s.style.setProperty("--i", i);
      s.textContent = w;
      kinetic.append(s, i < words.length - 1 ? " " : "");
    });
  }

  // ---- schematic map --------------------------------------------------------------------------------------------
  let plan = null;
  const project = (lat, lon) => {
    const p = plan.proj;
    return [p.off_x + (lon - p.lon_min) * p.k * p.scale, p.off_y + (p.lat_max - lat) * p.scale];
  };
  const overlap = (a, b) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
  const inside = (b) => b.width > 0 && b.x >= 0 && b.y >= 0 && b.x + b.width <= plan.width && b.y + b.height <= plan.height;
  function drawBase(svg) {
    svg.setAttribute("viewBox", `0 0 ${plan.width} ${plan.height}`);
    const defs = el("defs", {}, svg);
    const pat = el("pattern", { id: "hatch", width: 8, height: 8, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
    el("line", { x1: 0, y1: 0, x2: 0, y2: 8, class: "hatch-line" }, pat);
    const roads = el("g", { "aria-hidden": "true" }, svg);
    for (const d of plan.routes) el("path", { d, class: "road" }, roads);
    const sites = el("g", {}, svg);
    const shapes = plan.sites.map((s) => el("path", { d: s.d, class: `site site-${s.class}` }, sites).getBBox());
    // Site names sit in their own layer painted after the trucks, so a truck stopped at a site never covers its name.
    const vehicles = el("g", { class: "vehicles" }, svg);
    const names = el("g", { class: "site-names", "aria-hidden": "true" }, svg);
    const taken = [];
    plan.sites.forEach((s, i) => {
      if (s.class === "restricted") return;
      const label = el("text", { class: "site-name", "data-label": "site" }, names);
      label.textContent = s.name;
      // First spot (right, left, above, below) that stays on the sheet and clear of other sites and labels.
      const spots = [[s.cx + 14, s.cy + 5, "start"], [s.cx - 14, s.cy + 5, "end"], [s.cx, s.cy - 14, "middle"], [s.cx, s.cy + 24, "middle"]];
      const others = shapes.filter((_, j) => j !== i).concat(taken);
      let box = null;
      for (const [x, y, anchor] of spots) {
        label.setAttribute("x", x); label.setAttribute("y", y); label.setAttribute("text-anchor", anchor);
        box = label.getBBox();
        if (inside(box) && !others.some((o) => overlap(box, o))) break;
      }
      taken.push(box);
    });
    return vehicles;
  }

  // ---- live page ------------------------------------------------------------------------------------------------
  function live() {
    const svg = $("[data-map]");
    const empty = $("[data-empty]");
    const feed = $("[data-feed]");
    const feedEmpty = $("[data-feed-empty]");
    const conn = $("[data-conn]");
    const counts = $("[data-counts]");
    const vehicles = new Map();
    let layer = null;
    let total = { kalis: 0, naive: 0, truth: 0 };

    function vehicle(dev) {
      let v = vehicles.get(dev);
      if (v) return v;
      const truth = el("circle", { r: 3, class: "veh-truth", visibility: "hidden" }, layer);
      const naive = el("rect", { width: 12, height: 12, x: -6, y: -6, rx: 2, class: "veh-naive", visibility: "hidden" }, layer);
      const g = el("g", { class: "veh" }, layer);
      const a = el("a", { href: `/device/${encodeURIComponent(dev)}?lang=${lang}` }, g);
      el("title", {}, a).textContent = t("device.title", { device: dev });
      el("circle", { r: 9, class: "veh-kalis" }, a);
      const label = el("text", { x: 13, y: -11, class: "veh-label" }, a);
      g.dataset.dev = dev;
      label.textContent = dev;
      v = { g, label, truth, naive, silent: false };
      vehicles.set(dev, v);
      return v;
    }
    const place = (node, lat, lon) => {
      const [x, y] = project(lat, lon);
      node.setAttribute("visibility", "visible");
      if (node.tagName === "g") node.style.transform = `translate(${x}px, ${y}px)`;
      else node.setAttribute("transform", `translate(${x} ${y})`);
    };
    function position(u) {
      const v = vehicle(u.d);
      if (u.s === "kalis") place(v.g, u.lat, u.lon);
      else if (u.s === "naive") place(v.naive, u.lat, u.lon);
      else place(v.truth, u.lat, u.lon);
      if (!v.placed && u.s !== "kalis") { place(v.g, u.lat, u.lon); }
      if (u.s === "kalis") v.placed = true;
      empty.hidden = true;
    }
    function silence(dev, silent, since) {
      const v = vehicle(dev);
      v.g.classList.toggle("silent", !!silent);
      v.label.textContent = silent && since ? `${dev} ${t("status.silent", { time: clock(since).slice(0, 5) })}` : dev;
    }
    function tag(status, stream) {
      const s = document.createElement("span");
      const key = stream === "naive" ? "naive" : status;
      s.className = `tag tag-${key}`;
      s.textContent = stream === "naive" ? t("panel.naive") : t(`status.${status === "retract" ? "retract" : status}`);
      return s;
    }
    const feedNone = $("[data-feed-none]");
    const more = $("[data-more]");
    let filter = "all";
    let expanded = false;
    function plan_feed_visible() { return (plan && plan.feed_visible) || 1; }
    function applyFeed() {
      const items = [...feed.children];
      const match = items.filter((li) => filter === "all" || li.dataset.s === filter);
      const perPage = Math.max(1, plan_feed_visible());
      const cap = expanded ? Infinity : perPage;
      items.forEach((li) => { li.hidden = true; });
      match.slice(0, cap).forEach((li) => { li.hidden = false; });
      const rest = match.length - perPage;
      more.hidden = rest <= 0;
      more.textContent = expanded ? t("live.feed_less") : t("live.feed_more", { n: num.format(Math.max(rest, 0)) });
      more.setAttribute("aria-expanded", String(expanded));
      feedNone.hidden = !(items.length && !match.length);
    }
    more.addEventListener("click", () => { expanded = !expanded; applyFeed(); });
    for (const b of document.querySelectorAll("[data-filter] [data-f]")) {
      b.addEventListener("click", () => {
        filter = b.dataset.f;
        for (const o of document.querySelectorAll("[data-filter] [data-f]")) o.setAttribute("aria-checked", String(o === b));
        applyFeed();
      });
    }
    function addEvent(e, prepend = true) {
      if (e.status === "provisional" && e.s === "naive") return;
      const li = document.createElement("li");
      li.dataset.s = e.s === "kalis" ? "kalis" : "naive";
      if (e.s === "kalis") li.className = "k";
      const what = document.createElement("span");
      what.className = "what";
      what.textContent = t("event.label", { device: e.d, verb: t(e.type === "EXIT" ? "event.verb_exit" : "event.verb_enter"), fence: e.site_name || e.site });
      const when = document.createElement("span");
      when.className = "when";
      when.textContent = t("event.at", { time: clock(e.ts_event) });
      const meta = document.createElement("span");
      meta.className = "meta";
      meta.append(tag(e.status, e.s), when);
      li.append(what, meta);
      if (prepend) feed.prepend(li); else feed.append(li);
      while (feed.children.length > 40) feed.lastElementChild.remove();
      feedEmpty.hidden = true;
      applyFeed();
    }
    const fmt = (key, m) => {
      if (!m) return "–";
      const v = m[key];
      if (v == null) return "–";
      return num.format(v);
    };
    const note = document.querySelector("[data-note]");
    const pathV = (p) => document.querySelector(`[data-p="${p}"] [data-v]`);
    const fill = (key, v) => (v == null ? "–" : t(key, { n: v.toFixed(1) }));
    function dataPath(m) {
      if (!m || !m.path) return;
      const p = m.path;
      pathV("gen").textContent = t("path.gen_v", { n: num.format(vehicles.size) });
      pathV("correct").textContent = fill("path.correct_v", p.hold_s.kalis);
      pathV("page").textContent = fill("path.page_v", p.age_s.kalis);
      note.textContent = t("live.compare_note", { window: m.window_min, horizon: Math.round(m.horizon_s / 60) });
    }
    function metrics(m) {
      dataPath(m);
      for (const row of document.querySelectorAll("[data-m]")) {
        const [naive, kalis] = row.querySelectorAll("td");
        naive.textContent = fmt(row.dataset.m, m && m.naive);
        kalis.textContent = fmt(row.dataset.m, m && m.kalis);
      }
    }
    function showCounts() {
      pathV("relay").textContent = t("path.relay_v", { n: num.format((total.kalis || 0) + (total.naive || 0) + (total.truth || 0)) });
      counts.replaceChildren(...["naive", "kalis", "truth"].map((s) => {
        const c = document.createElement("span");
        c.className = `count count-${s}`;
        const b = document.createElement("b");
        b.textContent = num.format(total[s] || 0);
        c.append(b, ` ${t(`panel.${s}`)}`);
        return c;
      }));
    }

    getJSON("/api/map").then((p) => {
      plan = p; tz = p.tz || tz;
      layer = drawBase(svg);
      return getJSON("/api/state");
    }).then((st) => {
      if (!st) return;
      total = { ...total, ...st.counts };
      showCounts();
      for (const v of st.vehicles) {
        for (const s of ["truth", "naive", "kalis"]) if (v[s]) position({ d: v.d, s, ...v[s] });
        silence(v.d, v.state === "silent", v.silent_since);
      }
      st.feed.slice().reverse().forEach((e) => addEvent(e));
      metrics(st.metrics);
      declutter(true);
      stream();
    });

    let pending = [];
    function flush() {
      const batch = pending; pending = [];
      for (const u of batch) {
        if (u.t === "pos") { position(u); total[u.s] = (total[u.s] || 0) + 1; }
        else if (u.t === "health") silence(u.d, u.silent, u.silent_since);
        else if (u.t === "event") addEvent(u);
        else if (u.t === "metrics") metrics(u.m);
      }
      showCounts();
      declutter();
    }
    // Truck labels: first clear spot around the dot (right, left, below, above), else hidden; the dot and its link stay.
    const LABEL_SPOTS = [[13, -11, "start"], [-13, -11, "end"], [13, 24, "start"], [-13, 24, "end"]];
    let lastDeclutter = 0;
    function declutter(force) {
      const now = performance.now();
      if (!force && now - lastDeclutter < 1000) return;
      lastDeclutter = now;
      const at = new Map();
      for (const [dev, v] of vehicles) {
        const m = /translate\(([-\d.]+)px, ([-\d.]+)px\)/.exec(v.g.style.transform);
        if (m) at.set(dev, [+m[1], +m[2]]);
      }
      const dots = [...at].map(([dev, [x, y]]) => ({ dev, x: x - 9, y: y - 9, width: 18, height: 18 }));
      const boxes = [...svg.querySelectorAll("[data-label=site]")].map((n) => n.getBBox());
      for (const [dev, v] of [...vehicles].sort(([a], [b]) => a.localeCompare(b))) {
        const p = at.get(dev);
        if (!p) continue;
        v.label.style.visibility = "";
        let placed = null;
        for (const [dx, dy, anchor] of LABEL_SPOTS) {
          v.label.setAttribute("x", dx); v.label.setAttribute("y", dy); v.label.setAttribute("text-anchor", anchor);
          const r = v.label.getBBox();
          if (!r.width) { placed = r; break; }
          const box = { x: r.x + p[0], y: r.y + p[1], width: r.width, height: r.height };
          if (inside(box) && !boxes.some((o) => overlap(box, o)) && !dots.some((o) => o.dev !== dev && overlap(box, o))) { placed = box; break; }
        }
        if (placed) boxes.push(placed); else v.label.style.visibility = "hidden";
      }
    }
    function stream() {
      const es = new EventSource("/api/stream");
      es.onopen = () => { conn.classList.add("on"); conn.textContent = t("live.connected"); };
      es.onerror = () => { conn.classList.remove("on"); conn.textContent = t("live.offline"); };
      es.onmessage = (msg) => {
        if (!pending.length) requestAnimationFrame(flush);
        pending.push(JSON.parse(msg.data));
      };
    }
  }

  // ---- device page ----------------------------------------------------------------------------------------------
  function device() {
    const dev = $("[data-device]").dataset.device;
    Promise.all([getJSON("/api/map"), getJSON(`/api/device/${encodeURIComponent(dev)}`)]).then(([p, d]) => {
      plan = p; tz = p.tz || tz;
      if (!d) { $("[data-empty]").hidden = false; return; }
      drawBase($("[data-track]"));
      const track = $("[data-track]");
      const line = (pts, cls) => {
        if (pts.length < 2) return;
        el("path", { class: cls, d: "M" + pts.map((q) => project(q[2], q[3]).map((n) => n.toFixed(1)).join(",")).join(" L") }, track);
      };
      line(d.trails.naive, "track-naive");
      line(d.trails.kalis.slice().sort((a, b) => a[0] - b[0]), "track-kalis");
      plot($("[data-plot]"), d.trails.naive.length ? d.trails.naive : d.trails.kalis);
    });
  }
  function plot(svg, pts) {
    const W = 640, H = 400, L = 56, B = 40;
    const usable = pts.filter((q) => q[0] != null && q[1] != null);
    if (!usable.length) return;
    const xs = usable.map((q) => q[1]), ys = usable.map((q) => q[0]);
    const lo = Math.min(...xs, ...ys), hi = Math.max(...xs, ...ys) || lo + 1;
    const sx = (v) => L + ((v - lo) / (hi - lo || 1)) * (W - L - 12);
    const sy = (v) => H - B - ((v - lo) / (hi - lo || 1)) * (H - B - 12);
    el("line", { x1: L, y1: H - B, x2: W - 12, y2: H - B, class: "axis" }, svg);
    el("line", { x1: L, y1: 12, x2: L, y2: H - B, class: "axis" }, svg);
    el("line", { x1: sx(lo), y1: sy(lo), x2: sx(hi), y2: sy(hi), class: "diag" }, svg);
    const xl = el("text", { x: W - 12, y: H - 10, "text-anchor": "end", class: "axis-label" }, svg);
    xl.textContent = `${t("device.axis_arrival")} ${clock(lo)}–${clock(hi)}`;
    const yl = el("text", { x: 14, y: 18, class: "axis-label" }, svg);
    yl.textContent = t("device.axis_event");
    const dots = el("g", {}, svg);
    for (const q of usable) el("circle", { cx: sx(q[1]).toFixed(1), cy: sy(q[0]).toFixed(1), r: 2.2, class: "dot-arrival" }, dots);
  }

  // ---- health page ----------------------------------------------------------------------------------------------
  function health() {
    getJSON("/api/health").then((h) => {
      const tbody = $("[data-health]");
      if (!h || !h.devices.length) return;
      $("[data-empty]").hidden = true;
      for (const d of h.devices) {
        const tr = document.createElement("tr");
        const name = document.createElement("td");
        const a = document.createElement("a");
        a.href = `/device/${encodeURIComponent(d.d)}?lang=${lang}`;
        a.textContent = d.d;
        name.append(a);
        const state = document.createElement("td");
        state.textContent = d.silent ? t("status.silent", { time: clock(d.silent_since).slice(0, 5) }) : t("health.ok");
        if (d.silent) state.className = "state-silent";
        tr.append(name, state);
        for (const k of ["received", "late", "duplicates", "jumps", "too_late"]) {
          const td = document.createElement("td");
          td.textContent = d[k] ?? "–";
          tr.append(td);
        }
        const skew = document.createElement("td");
        skew.textContent = d.skew_s ? t("metric.seconds", { n: d.skew_s }) : "0 s";
        tr.append(skew);
        tbody.append(tr);
      }
    });
  }

  if (page === "live") live();
  else if (page === "device") device();
  else if (page === "health") health();
})();
