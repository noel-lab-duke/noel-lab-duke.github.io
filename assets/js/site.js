/* Noel Lab: mobile menu, abstract toggles, publication filters. No dependencies. */
(function () {
  "use strict";

  /* Mobile menu */
  var toggle = document.querySelector(".nav-toggle");
  var nav = document.getElementById("site-nav");
  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      var open = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!open));
      nav.classList.toggle("open", !open);
    });
  }

  /* Abstract buttons */
  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-toggle-abstract]");
    if (!btn) return;
    var box = btn.closest(".pub").querySelector(".pub-abstract");
    var open = btn.getAttribute("aria-expanded") === "true";
    btn.setAttribute("aria-expanded", String(!open));
    box.classList.toggle("open", !open);
  });

  /* Research pictures: dash buttons switch the image and caption */
  document.querySelectorAll("[data-slides]").forEach(function (fig) {
    var imgs = fig.querySelectorAll(".slides__img");
    var dots = fig.querySelectorAll(".slides__dots button");
    var cap = fig.querySelector(".slides__caption");
    /* Fetch the other slides once the picture is on screen, so a click shows them at once
       (hidden lazy images otherwise only start downloading when first shown). */
    var preload = function () { imgs.forEach(function (im) { im.loading = "eager"; }); };
    if (imgs.length > 1) {
      if ("IntersectionObserver" in window) {
        var io = new IntersectionObserver(function (entries) {
          if (entries.some(function (e) { return e.isIntersecting; })) { preload(); io.disconnect(); }
        }, { rootMargin: "200px" });
        io.observe(fig);
      } else { preload(); }
    }
    dots.forEach(function (dot, i) {
      dot.addEventListener("click", function () {
        imgs.forEach(function (im, k) { im.hidden = k !== i; });
        dots.forEach(function (d, k) { d.setAttribute("aria-pressed", String(k === i)); });
        if (cap) cap.textContent = imgs[i].getAttribute("data-caption") || "";
      });
    });
  });

  /* Carousels: horizontal snap-scrolling tracks with prev/next buttons */
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.querySelectorAll("[data-carousel]").forEach(function (carousel) {
    var track = carousel.querySelector("[data-carousel-track]");
    var nav = carousel.querySelector("[data-carousel-nav]");
    var prev = carousel.querySelector("[data-carousel-prev]");
    var next = carousel.querySelector("[data-carousel-next]");
    if (!track || !nav || !prev || !next) return;
    var step = function () {
      var card = track.firstElementChild;
      var gap = parseFloat(getComputedStyle(track).columnGap) || 0;
      return card ? card.getBoundingClientRect().width + gap : track.clientWidth;
    };
    var update = function () {
      var max = track.scrollWidth - track.clientWidth;
      nav.hidden = max <= 2;
      prev.disabled = track.scrollLeft <= 2;
      next.disabled = track.scrollLeft >= max - 2;
    };
    var go = function (dir) { track.scrollBy({ left: dir * step(), behavior: reduceMotion ? "auto" : "smooth" }); };
    prev.addEventListener("click", function () { go(-1); });
    next.addEventListener("click", function () { go(1); });
    track.addEventListener("keydown", function (e) {
      if (e.key === "ArrowLeft") { e.preventDefault(); go(-1); }
      if (e.key === "ArrowRight") { e.preventDefault(); go(1); }
    });
    track.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    update();
  });

  /* Gallery: album filter + lightbox */
  var gallery = document.getElementById("gallery");
  var lb = document.getElementById("lightbox");
  if (gallery && lb) {
    var items = function () {
      return Array.prototype.filter.call(gallery.querySelectorAll(".g-item"), function (f) { return !f.hidden; });
    };
    var current = 0;
    var lbImg = lb.querySelector("img");
    var lbCap = lb.querySelector("figcaption");
    var show = function (i) {
      var list = items();
      if (!list.length) return;
      current = (i + list.length) % list.length;
      var fig = list[current];
      var img = fig.querySelector("img");
      var cap = fig.querySelector("figcaption");
      lbImg.src = img.currentSrc || img.src;
      lbImg.alt = img.alt;
      lbCap.innerHTML = cap ? cap.innerHTML : "";
      lbCap.hidden = !cap;
    };
    gallery.addEventListener("click", function (e) {
      var b = e.target.closest(".g-open");
      if (!b) return;
      show(items().indexOf(b.closest(".g-item")));
      if (lb.showModal) lb.showModal(); else lb.setAttribute("open", "");
    });
    lb.querySelector(".lb-prev").addEventListener("click", function () { show(current - 1); });
    lb.querySelector(".lb-next").addEventListener("click", function () { show(current + 1); });
    lb.querySelector(".lb-close").addEventListener("click", function () { lb.close(); });
    lb.addEventListener("click", function (e) { if (e.target === lb) lb.close(); });
    lb.addEventListener("keydown", function (e) {
      if (e.key === "ArrowLeft") show(current - 1);
      if (e.key === "ArrowRight") show(current + 1);
    });
    /* Justified rows: a photo's flex-grow and basis are proportional to its aspect ratio,
       so photos in a row end up the same height. */
    var rowHeight = function () { return window.innerWidth < 600 ? 150 : 230; };
    var justify = function () {
      var h = rowHeight();
      gallery.querySelectorAll(".g-item").forEach(function (f) {
        var img = f.querySelector("img");
        var ar = parseFloat(f.getAttribute("data-ar")) ||
          (img && img.naturalWidth ? img.naturalWidth / img.naturalHeight : 0);
        if (ar) f.style.flex = ar + " 1 " + Math.round(ar * h) + "px";
      });
    };
    justify();
    gallery.querySelectorAll("img").forEach(function (img) {
      if (!img.complete) img.addEventListener("load", justify);
    });
    window.addEventListener("resize", justify);

    var gf = document.querySelector("[data-gallery-filter]");
    if (gf) gf.addEventListener("click", function (e) {
      var c = e.target.closest(".chip");
      if (!c) return;
      var v = c.getAttribute("data-value");
      gf.querySelectorAll(".chip").forEach(function (x) { x.setAttribute("aria-pressed", String(x === c)); });
      gallery.querySelectorAll(".g-item").forEach(function (f) { f.hidden = !!v && f.dataset.album !== v; });
      justify();
    });
  }

  /* Publication filters */
  var list = document.getElementById("pub-list");
  if (!list) return;
  var q = document.getElementById("pub-q");
  var count = document.getElementById("pub-count");
  var empty = document.getElementById("pub-empty");
  var state = { type: "", topic: "", q: "" };

  var params = new URLSearchParams(location.search);
  state.type = params.get("type") || "";
  state.topic = params.get("topic") || "";
  state.q = params.get("q") || "";
  if (q) q.value = state.q;

  function syncChips() {
    document.querySelectorAll(".chips[data-filter]").forEach(function (group) {
      var key = group.getAttribute("data-filter");
      group.querySelectorAll(".chip").forEach(function (c) {
        c.setAttribute("aria-pressed", String(c.getAttribute("data-value") === state[key]));
      });
    });
  }

  function apply() {
    var words = state.q.toLowerCase().split(/\s+/).filter(Boolean);
    var shown = 0;
    list.querySelectorAll(".pub-year").forEach(function (year) {
      var any = false;
      year.querySelectorAll(".pub").forEach(function (p) {
        var ok = (!state.type || p.dataset.type === state.type) &&
          (!state.topic || (" " + p.dataset.topics + " ").indexOf(" " + state.topic + " ") >= 0) &&
          words.every(function (w) { return p.dataset.search.indexOf(w) >= 0; });
        p.hidden = !ok;
        if (ok) { any = true; shown++; }
      });
      year.hidden = !any;
    });
    count.textContent = shown + (shown === 1 ? " paper" : " papers");
    empty.style.display = shown ? "none" : "block";
    syncChips();
    var p = new URLSearchParams();
    if (state.type) p.set("type", state.type);
    if (state.topic) p.set("topic", state.topic);
    if (state.q) p.set("q", state.q);
    var qs = p.toString();
    history.replaceState(null, "", location.pathname + (qs ? "?" + qs : ""));
  }

  document.querySelectorAll(".chips[data-filter]").forEach(function (group) {
    var key = group.getAttribute("data-filter");
    group.addEventListener("click", function (e) {
      var c = e.target.closest(".chip");
      if (!c) return;
      var v = c.getAttribute("data-value");
      state[key] = (key === "topic" && state.topic === v) ? "" : v;
      apply();
    });
  });
  if (q) q.addEventListener("input", function () { state.q = q.value.trim(); apply(); });
  var reset = document.getElementById("pub-reset");
  if (reset) reset.addEventListener("click", function () {
    state = { type: "", topic: "", q: "" }; if (q) q.value = ""; apply();
  });
  apply();
})();
