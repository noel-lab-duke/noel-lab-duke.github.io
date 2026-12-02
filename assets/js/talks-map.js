/* Talks map: zoomable world map with one pin per city, plus a panel to step through
   locations and the talks given there. Data comes from _data/talks.yml and
   _data/geocodes.yml (embedded in the page as JSON). Needs d3 v7 and topojson-client. */
(function () {
  "use strict";
  var stage = document.getElementById("map-stage");
  if (!stage || !window.d3 || !window.topojson) return;

  var d3 = window.d3;
  var ALL = JSON.parse(document.getElementById("talks-data").textContent);
  var GEO = JSON.parse(document.getElementById("geo-data").textContent) || {};
  var WORLD_URL = stage.getAttribute("data-world");
  var WORLD_INTEGRITY = stage.getAttribute("data-world-integrity");
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  ALL.forEach(function (t, i) {
    t._i = i;
    var g = (t.lat != null && t.lon != null) ? { lat: +t.lat, lon: +t.lon } : GEO[t.location];
    t._ll = g ? [g.lon, g.lat] : null;
  });

  var el = {
    panel: document.getElementById("map-panel"),
    speaker: document.getElementById("filter-speaker"),
    type: document.getElementById("filter-type"),
    zoomOut: document.getElementById("zoom-out"),
    zoomIn: document.getElementById("zoom-in"),
    reset: document.getElementById("zoom-reset"),
    pct: document.getElementById("zoom-pct")
  };
  var state = { speaker: "", type: "", loc: 0, talk: 0 };
  var groups = [];

  function fmtDate(t) {
    var p = String(t.date).slice(0, 10).split("-");
    var m = MONTHS[+p[1] - 1];
    return t.approx ? m + " " + p[0] : m + " " + (+p[2]) + ", " + p[0];
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function pad(n) { return n < 10 ? "0" + n : String(n); }

  function buildGroups() {
    var byKey = {};
    ALL.forEach(function (t) {
      if (!t._ll) return;
      if (state.speaker && t.speaker !== state.speaker) return;
      if (state.type && t.type !== state.type) return;
      var key = t._ll[0].toFixed(2) + "," + t._ll[1].toFixed(2);
      (byKey[key] = byKey[key] || { key: key, place: t.location, ll: t._ll, talks: [] }).talks.push(t);
    });
    groups = Object.keys(byKey).map(function (k) { return byKey[k]; });
    groups.forEach(function (g) { g.talks.sort(function (a, b) { return String(b.date).localeCompare(String(a.date)); }); });
    groups.sort(function (a, b) { return String(b.talks[0].date).localeCompare(String(a.talks[0].date)); });
  }

  /* ── map ──────────────────────────────────────────────── */
  var svg = d3.select(stage).append("svg")
    .attr("role", "img").attr("tabindex", 0)
    .attr("aria-label", "World map of talk locations. Use plus and minus to zoom, arrow keys to pan, zero to reset.");
  var gWorld = svg.append("g");
  var gGrat = gWorld.append("path").attr("class", "graticule");
  var gLand = gWorld.append("path").attr("class", "land");
  var gBorders = gWorld.append("path").attr("class", "borders");
  var gPins = svg.append("g");
  var projection = d3.geoNaturalEarth1();
  var path = d3.geoPath(projection);
  var land, borders, fitTarget;
  var W = 0, H = 0, transform = d3.zoomIdentity;

  var zoom = d3.zoom().scaleExtent([1, 16])
    .on("zoom", function (e) {
      transform = e.transform;
      gWorld.attr("transform", transform);
      placePins();
      el.pct.textContent = Math.round(transform.k * 100) + "%";
    });
  svg.call(zoom).on("dblclick.zoom", null);

  function size() {
    var r = stage.getBoundingClientRect();
    W = Math.max(280, r.width); H = Math.max(200, r.height);
    svg.attr("viewBox", "0 0 " + W + " " + H);
    projection.fitExtent([[10, 10], [W - 10, H - 10]], fitTarget);
    zoom.translateExtent([[0, 0], [W, H]]).extent([[0, 0], [W, H]]);
    gGrat.attr("d", path(d3.geoGraticule10()));
    gLand.attr("d", path(land));
    gBorders.attr("d", path(borders));
    placePins();
  }

  function screenXY(ll) {
    var p = projection(ll);
    return transform.apply(p);
  }

  function drawPins() {
    var sel = gPins.selectAll("g.pin").data(groups, function (d) { return d.key; });
    sel.exit().remove();
    var enter = sel.enter().append("g").attr("class", "pin").attr("tabindex", 0).attr("role", "button");
    enter.append("circle").attr("class", "halo");
    enter.append("circle").attr("class", "dot");
    enter.append("text");
    enter.on("click", function (e, d) { select(groups.indexOf(d), 0, false); })
      .on("keydown", function (e, d) {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(groups.indexOf(d), 0, false); }
      });
    var all = enter.merge(sel);
    all.classed("multi", function (d) { return d.talks.length > 1; })
      .attr("aria-label", function (d) { return d.place + ": " + d.talks.length + (d.talks.length > 1 ? " talks" : " talk"); });
    all.select("circle.dot").attr("r", function (d) { return d.talks.length > 1 ? 10 : 6; });
    all.select("circle.halo").attr("r", function (d) { return d.talks.length > 1 ? 15 : 11; });
    all.select("text").text(function (d) { return d.talks.length > 1 ? d.talks.length : ""; });
    // Draw recent locations last so they sit on top
    all.sort(function (a, b) { return String(a.talks[0].date).localeCompare(String(b.talks[0].date)); });
    placePins();
    markActive();
  }

  function placePins() {
    gPins.selectAll("g.pin").attr("transform", function (d) {
      var p = screenXY(d.ll);
      return "translate(" + p[0].toFixed(1) + "," + p[1].toFixed(1) + ")";
    });
  }

  function markActive() {
    var cur = groups[state.loc];
    gPins.selectAll("g.pin").classed("active", function (d) { return d === cur; });
    var node = gPins.selectAll("g.pin.active").node();
    if (node) node.parentNode.appendChild(node);
  }

  function ensureVisible(g) {
    var p = screenXY(g.ll);
    if (p[0] < 30 || p[0] > W - 30 || p[1] < 30 || p[1] > H - 30) {
      var q = projection(g.ll);
      svg.transition().duration(500).call(zoom.translateTo, q[0], q[1]);
    }
  }

  /* ── panel ────────────────────────────────────────────── */
  function renderPanel() {
    if (!groups.length) {
      el.panel.innerHTML = '<div class="panel-top"><span>No talks</span></div><p class="talk-count">Nothing matches these filters.</p>';
      return;
    }
    var g = groups[state.loc];
    var t = g.talks[state.talk];
    var heading = t.title || t.event;
    var links = [];
    if (t.url) links.push('<a href="' + esc(t.url) + '">Event details ↗</a>');
    if (t.slides) links.push('<a href="' + esc(t.slides) + '">Slides ↗</a>');
    if (t.video) links.push('<a href="' + esc(t.video) + '">Watch recording ↗</a>');
    el.panel.innerHTML =
      '<div class="panel-top"><span>Location ' + pad(state.loc + 1) + " / " + pad(groups.length) + "</span>" +
      '<span class="pager"><button type="button" data-loc="-1" aria-label="Previous location"' + (state.loc === 0 ? " disabled" : "") + ">←</button>" +
      '<button type="button" data-loc="1" aria-label="Next location"' + (state.loc === groups.length - 1 ? " disabled" : "") + ">→</button></span></div>" +
      '<div class="place">' + esc(g.place) + "</div>" +
      '<div class="talk-count">' + g.talks.length + (g.talks.length > 1 ? " talks" : " talk") + " here</div>" +
      '<div class="talk" aria-live="polite">' +
      "<time>" + esc(fmtDate(t)) + " · " + esc(t.type || "Talk") + "</time>" +
      "<h3>" + esc(heading) + "</h3>" +
      '<div class="who">' + esc(t.speaker) + "</div>" +
      (t.title ? '<div class="ev">' + esc(t.event) + "</div>" : "") +
      (t.summary ? '<div class="ev">' + esc(t.summary) + "</div>" : "") +
      '<div class="where">' + esc([t.venue, t.location].filter(Boolean).join(" · ")) + "</div>" +
      (links.length ? '<div class="links">' + links.join("") + "</div>" : "") +
      "</div>" +
      (g.talks.length > 1 ?
        '<div class="talk-nav"><span>Talk ' + (state.talk + 1) + " of " + g.talks.length + "</span>" +
        '<span class="pager"><button type="button" data-talk="-1" aria-label="Previous talk"' + (state.talk === 0 ? " disabled" : "") + ">←</button>" +
        '<button type="button" data-talk="1" aria-label="Next talk"' + (state.talk === g.talks.length - 1 ? " disabled" : "") + ">→</button></span></div>" : "");
  }

  el.panel.addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (!b || b.disabled) return;
    if (b.hasAttribute("data-loc")) select(state.loc + (+b.getAttribute("data-loc")), 0, true);
    if (b.hasAttribute("data-talk")) { state.talk += +b.getAttribute("data-talk"); renderPanel(); }
  });

  function select(loc, talk, pan) {
    if (!groups.length) { renderPanel(); return; }
    state.loc = Math.max(0, Math.min(groups.length - 1, loc));
    state.talk = Math.max(0, Math.min(groups[state.loc].talks.length - 1, talk || 0));
    markActive();
    renderPanel();
    if (pan) ensureVisible(groups[state.loc]);
  }

  /* ── controls ─────────────────────────────────────────── */
  el.zoomIn.addEventListener("click", function () { svg.transition().duration(250).call(zoom.scaleBy, 1.6); });
  el.zoomOut.addEventListener("click", function () { svg.transition().duration(250).call(zoom.scaleBy, 1 / 1.6); });
  el.reset.addEventListener("click", function () { svg.transition().duration(350).call(zoom.transform, d3.zoomIdentity); });
  svg.on("keydown", function (e) {
    var step = 60;
    var acts = {
      "+": function () { svg.call(zoom.scaleBy, 1.4); }, "=": function () { svg.call(zoom.scaleBy, 1.4); },
      "-": function () { svg.call(zoom.scaleBy, 1 / 1.4); }, "0": function () { svg.call(zoom.transform, d3.zoomIdentity); },
      ArrowLeft: function () { svg.call(zoom.translateBy, step / transform.k, 0); },
      ArrowRight: function () { svg.call(zoom.translateBy, -step / transform.k, 0); },
      ArrowUp: function () { svg.call(zoom.translateBy, 0, step / transform.k); },
      ArrowDown: function () { svg.call(zoom.translateBy, 0, -step / transform.k); }
    };
    if (e.target === svg.node() && acts[e.key]) { e.preventDefault(); acts[e.key](); }
  });

  function onFilter() {
    state.speaker = el.speaker ? el.speaker.value : "";
    state.type = el.type ? el.type.value : "";
    buildGroups();
    drawPins();
    select(0, 0, false);
  }
  if (el.speaker) el.speaker.addEventListener("change", onFilter);
  if (el.type) el.type.addEventListener("change", onFilter);

  /* "Show on map" buttons in the archive list */
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-show-talk]");
    if (!b) return;
    var i = +b.getAttribute("data-show-talk");
    var t = ALL[i];
    if ((state.speaker && t.speaker !== state.speaker) || (state.type && t.type !== state.type)) {
      if (el.speaker) el.speaker.value = "";
      if (el.type) el.type.value = "";
      onFilter();
    }
    for (var gi = 0; gi < groups.length; gi++) {
      var ti = groups[gi].talks.indexOf(t);
      if (ti >= 0) {
        document.getElementById("talk-map").scrollIntoView({ behavior: "smooth", block: "start" });
        select(gi, ti, true);
        return;
      }
    }
  });

  /* ── boot ─────────────────────────────────────────────── */
  d3.json(WORLD_URL, WORLD_INTEGRITY ? { integrity: WORLD_INTEGRITY, mode: "cors" } : undefined).then(function (world) {
    var countries = topojson.feature(world, world.objects.countries);
    countries.features = countries.features.filter(function (f) { return f.id !== "010"; }); // drop Antarctica
    land = countries;
    borders = topojson.mesh(world, world.objects.countries, function (a, b) { return a !== b; });
    fitTarget = countries;
    buildGroups();
    size();
    drawPins();
    select(0, 0, false);
    if (window.ResizeObserver) new ResizeObserver(function () { size(); }).observe(stage);
    stage.classList.add("ready");
  }).catch(function () {
    el.panel.innerHTML = '<p class="talk-count">The map could not load. The full list of talks is below.</p>';
  });
})();
