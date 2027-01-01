// Paint: every shot Shaquille O'Neal took from 1996 to 2011, drawn where he took it.
// The companion to Range. Reads window.PAINT_DATA (pipeline/build_threes.py --all-shots)
// and, for the comparison, window.RANGE_DATA. Court units are tenths of a foot from the basket.
(function () {
  "use strict";
  var D = window.PAINT_DATA, R = window.RANGE_DATA, d3 = window.d3;
  if (!D || !d3) return;

  var S = D.shots, N = S.d.length, NOLOC = D.no_location;
  var TEAM = {
    ATL: "Atlanta", BKN: "Brooklyn", BOS: "Boston", CHA: "Charlotte", CHI: "Chicago", CLE: "Cleveland", DAL: "Dallas", DEN: "Denver",
    DET: "Detroit", GSW: "Golden State", HOU: "Houston", IND: "Indiana", LAC: "L.A. Clippers", LAL: "L.A. Lakers", MEM: "Memphis",
    MIA: "Miami", MIL: "Milwaukee", MIN: "Minnesota", NOP: "New Orleans", NYK: "New York", OKC: "Oklahoma City", ORL: "Orlando",
    PHI: "Philadelphia", PHX: "Phoenix", POR: "Portland", SAC: "Sacramento", SAS: "San Antonio", TOR: "Toronto", UTA: "Utah", WAS: "Washington"
  };
  var FAR = { x0: -250, x1: 250, y0: -52.5, y1: 470 }, NEAR = { x0: -150, x1: 150, y0: -52.5, y1: 215 };
  var HOT = "178,158,255", GOLD = "255,199,44", MISS = "rgba(120,140,190,0.38)", LINE = "rgba(170,195,235,0.26)";
  var POSTER = /[?&]poster\b/.test(location.search), COMP = /[?&]comp\b/.test(location.search);
  if (POSTER) document.body.classList.add("poster");
  if (COMP) document.body.classList.add("comp");

  var first = new Date(D.first_day + "T00:00:00Z");
  var longDate = d3.utcFormat("%b %-d, %Y"), comma = d3.format(",");
  function when(i) { return new Date(first.getTime() + S.d[i] * 864e5); }
  function made(i) { return (S.f[i] & 1) === 1; }
  function playoff(i) { return (S.f[i] & 2) === 2; }
  function home(i) { return (S.f[i] & 4) === 4; }
  function team(i) { return TEAM[D.teams[S.o[i]]] || D.teams[S.o[i]]; }
  function feet(i) { return S.x[i] !== NOLOC ? Math.hypot(S.x[i], S.y[i]) / 10 : S.ft[i]; }
  function $(id) { return document.getElementById(id); }

  var state = { mode: "regular", k: 0, misses: false, lines: true, playing: false, zoom: false };
  var order = [], cum = [0], cumNear = [0];
  var canvas = $("court"), ctx = canvas.getContext("2d"), scrub = $("scrub"), tip = $("tip");
  var W = 0, H = 0, V = FAR, scale = 1, sprite = null, spriteR = 3, finder = null, finderPos = [];

  // ---- a court on any canvas
  function courtLines(g, px, py, k, view) {
    g.save();
    g.strokeStyle = LINE; g.lineWidth = Math.max(1, k * 0.9);
    g.beginPath();
    g.moveTo(px(-250), py(view.y1)); g.lineTo(px(-250), py(-52.5)); g.lineTo(px(250), py(-52.5)); g.lineTo(px(250), py(view.y1));
    g.moveTo(px(-250), py(417.5)); g.lineTo(px(250), py(417.5));
    g.moveTo(px(-80), py(-52.5)); g.lineTo(px(-80), py(137.5)); g.lineTo(px(80), py(137.5)); g.lineTo(px(80), py(-52.5));
    g.moveTo(px(-30), py(-12.5)); g.lineTo(px(30), py(-12.5));
    g.moveTo(px(-220), py(-52.5)); g.lineTo(px(-220), py(89.5));
    g.moveTo(px(220), py(-52.5)); g.lineTo(px(220), py(89.5));
    g.stroke();
    var corner = Math.atan2(89.5, 220);
    g.beginPath(); g.arc(px(0), py(0), 237.5 * k, -corner, -(Math.PI - corner), true); g.stroke();
    g.beginPath(); g.arc(px(0), py(0), 7.5 * k, 0, Math.PI * 2); g.stroke();
    g.beginPath(); g.arc(px(0), py(137.5), 60 * k, 0, Math.PI * 2); g.stroke();
    g.beginPath(); g.arc(px(0), py(417.5), 60 * k, 0, Math.PI * 2); g.stroke();
    g.restore();
  }
  function glow(rgb, r, core) {
    var size = Math.ceil(r * 4), c = document.createElement("canvas");
    c.width = c.height = size;
    var g = c.getContext("2d"), m = size / 2, grad = g.createRadialGradient(m, m, 0, m, m, m);
    grad.addColorStop(0, core);
    grad.addColorStop(0.3, "rgba(" + rgb + ",0.85)");
    grad.addColorStop(1, "rgba(" + rgb + ",0)");
    g.fillStyle = grad; g.fillRect(0, 0, size, size);
    return c;
  }

  function px(x) { return (x - V.x0) * scale; }
  function py(y) { return H - (y - V.y0) * scale; }
  function drawn(i) { return S.x[i] !== NOLOC && S.y[i] <= V.y1 && S.x[i] >= V.x0 && S.x[i] <= V.x1; }

  function refilter() {
    order = [];
    for (var i = 0; i < N; i++) {
      var p = playoff(i);
      if ((state.mode === "regular" && p) || (state.mode === "playoffs" && !p)) continue;
      order.push(i);
    }
    cum = new Array(order.length + 1); cumNear = new Array(order.length + 1);
    cum[0] = cumNear[0] = 0;
    for (var n = 0; n < order.length; n++) {
      var hit = made(order[n]);
      cum[n + 1] = cum[n] + (hit ? 1 : 0);
      cumNear[n + 1] = cumNear[n] + (hit && feet(order[n]) <= 5 ? 1 : 0);
    }
    scrub.max = order.length;
    state.k = order.length; scrub.value = state.k;
    buildFinder(); draw(); seasonsChart();
  }

  function draw() {
    var k = state.k, n, i;
    ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, W, H);
    if (state.lines) courtLines(ctx, px, py, scale, V);
    if (state.misses) {
      ctx.fillStyle = MISS;
      var m = Math.max(1.6, scale * 1.3);
      for (n = 0; n < k; n++) { i = order[n]; if (!made(i) && drawn(i)) ctx.fillRect(px(S.x[i]) - m / 2, py(S.y[i]) - m / 2, m, m); }
    }
    ctx.globalCompositeOperation = "lighter";
    ctx.globalAlpha = state.zoom ? 0.34 : 0.3;
    for (n = 0; n < k; n++) { i = order[n]; if (made(i) && drawn(i)) ctx.drawImage(sprite, px(S.x[i]) - spriteR, py(S.y[i]) - spriteR, spriteR * 2, spriteR * 2); }
    if (state.playing) {
      ctx.globalAlpha = 1;
      for (n = Math.max(0, k - 14); n < k; n++) { i = order[n]; if (made(i) && drawn(i)) ctx.drawImage(sprite, px(S.x[i]) - spriteR * 2, py(S.y[i]) - spriteR * 2, spriteR * 4, spriteR * 4); }
    }
    ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1;
    count();
  }

  function count() {
    var k = state.k, makes = cum[k];
    $("made").textContent = comma(makes);
    $("taken").textContent = "made of " + comma(k) + (k ? "  ·  " + (100 * makes / k).toFixed(1) + "%" : "");
    $("near").textContent = makes ? (100 * cumNear[k] / makes).toFixed(0) + "% of the makes from 5 feet or closer" : "";
    $("when").textContent = k ? (k === order.length ? "Nov 1996 through " : "") + longDate(when(order[k - 1])) + (state.mode === "both" ? ", playoffs included" : state.mode === "playoffs" ? ", playoffs" : ", regular season") : "November 1996";
  }

  function size() {
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    V = state.zoom ? NEAR : FAR;
    W = canvas.parentNode.clientWidth;
    scale = W / (V.x1 - V.x0);
    H = Math.round((V.y1 - V.y0) * scale);
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    canvas.style.height = H + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    spriteR = Math.max(2.3, Math.min(5.5, scale * 2.25));
    sprite = glow(HOT, spriteR, "rgba(244,238,255,1)");
    buildFinder(); draw();
  }

  // ---- hover
  function buildFinder() {
    finderPos = [];
    var pts = [];
    for (var n = 0; n < order.length; n++) {
      var i = order[n];
      if (!drawn(i) || (!made(i) && !state.misses)) continue;
      finderPos.push(n); pts.push([px(S.x[i]), py(S.y[i])]);
    }
    finder = pts.length ? { d: d3.Delaunay.from(pts), pts: pts } : null;
  }
  canvas.addEventListener("pointermove", function (ev) {
    if (!finder) return;
    var box = canvas.getBoundingClientRect(), x = ev.clientX - box.left, y = ev.clientY - box.top;
    var at = finder.d.find(x, y), p = finder.pts[at], n = finderPos[at];
    if (n >= state.k || Math.hypot(p[0] - x, p[1] - y) > 22) { tip.hidden = true; return; }
    var i = order[n];
    tip.innerHTML = "<b>" + (made(i) ? "Made" : "Missed") + "</b><br>" + [longDate(when(i)), (home(i) ? "vs " : "at ") + team(i), S.ft[i] + " ft", "Q" + (S.q[i] > 4 ? "OT" : S.q[i])].join(" · ") + (playoff(i) ? " · playoffs" : "");
    tip.style.left = Math.min(Math.max(p[0], 90), W - 90) + "px";
    tip.style.top = Math.max(p[1], 60) + "px";
    tip.hidden = false;
  });
  canvas.addEventListener("pointerleave", function () { tip.hidden = true; });

  // ---- play and scrub
  var raf = 0;
  function stop() { state.playing = false; cancelAnimationFrame(raf); $("play").textContent = state.k >= order.length ? "Play again" : "Play"; draw(); }
  function play() {
    if (state.k >= order.length) state.k = 0;
    state.playing = true; tip.hidden = true; $("play").textContent = "Pause";
    var perFrame = Math.max(1, order.length / (26 * 60));
    (function tick() {
      state.k = Math.min(order.length, Math.ceil(state.k + perFrame));
      scrub.value = state.k; draw();
      if (state.k >= order.length) { stop(); return; }
      raf = requestAnimationFrame(tick);
    })();
  }
  $("play").addEventListener("click", function () { state.playing ? stop() : play(); });
  scrub.addEventListener("input", function () { if (state.playing) stop(); state.k = +scrub.value; draw(); });
  $("misses").addEventListener("change", function () { state.misses = this.checked; buildFinder(); draw(); });
  $("lines").addEventListener("change", function () { state.lines = this.checked; draw(); });
  $("zoom").addEventListener("change", function () { state.zoom = this.checked; size(); });
  Array.prototype.forEach.call(document.querySelectorAll("[data-mode]"), function (button) {
    button.addEventListener("click", function () {
      if (state.playing) stop();
      state.mode = button.getAttribute("data-mode");
      Array.prototype.forEach.call(document.querySelectorAll("[data-mode]"), function (b) { b.setAttribute("aria-pressed", b === button ? "true" : "false"); });
      refilter();
    });
  });

  // ---- the free throws: one square each, season by season
  var career = (D.career && D.career.regular) || [], wallIndex = [];
  function wall() {
    var c = $("wall"), host = c.parentNode, width = host.clientWidth, dpr = Math.min(window.devicePixelRatio || 1, 2);
    var total = d3.sum(career, function (s) { return s.fta; }), good = d3.sum(career, function (s) { return s.ftm; });
    if (!total) { c.parentNode.parentNode.hidden = true; return; }
    var unit = Math.max(3, Math.floor(width / 170)), cols = Math.floor(width / unit), rows = Math.ceil(total / cols);
    c.width = Math.round(width * dpr); c.height = Math.round(rows * unit * dpr); c.style.height = rows * unit + "px";
    var g = c.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    wallIndex = [];
    var at = 0, side = unit - 1;
    career.forEach(function (s, si) {
      for (var j = 0; j < s.fta; j++, at++) {
        // Only the season totals are known, so the makes are spread evenly through each season.
        var hit = Math.floor((j + 1) * s.ftm / s.fta) > Math.floor(j * s.ftm / s.fta);
        g.fillStyle = hit ? "rgb(" + HOT + ")" : "rgba(120,140,190,0.26)";
        g.fillRect((at % cols) * unit, Math.floor(at / cols) * unit, side, side);
        wallIndex.push(si);
      }
    });
    c._geo = { unit: unit, cols: cols };
    var fg = d3.sum(career, function (s) { return s.fgm; }) / d3.sum(career, function (s) { return s.fga; });
    $("wall-note").innerHTML = "Teams could not keep him from the basket, so they fouled him. One square for each of his <b>" + comma(total) + "</b> regular-season free throws, 1992 to 2011. <b>" +
      comma(good) + "</b> went in and <b>" + comma(total - good) + "</b> did not: " + (100 * good / total).toFixed(1) + "%. The math worked for the defense. Two of his free throws were worth about <b>" +
      (2 * good / total).toFixed(2) + " points</b>. One of his shots was worth about <b>" + (2 * fg).toFixed(2) + "</b>.";
  }
  $("wall").addEventListener("pointermove", function (ev) {
    var c = $("wall"), geo = c._geo, box = c.getBoundingClientRect(), t = $("wall-tip");
    if (!geo) return;
    var at = Math.floor((ev.clientY - box.top) / geo.unit) * geo.cols + Math.floor((ev.clientX - box.left) / geo.unit);
    if (at < 0 || at >= wallIndex.length) { t.hidden = true; return; }
    var s = career[wallIndex[at]];
    t.innerHTML = "<b>" + s.season + "</b> · " + s.team.split("/").map(function (code) { return TEAM[code] || code; }).join(" and ") + "<br>" + comma(s.ftm) + " of " + comma(s.fta) + " · " + (100 * s.ftm / s.fta).toFixed(1) + "%";
    t.style.left = Math.min(Math.max(ev.clientX - box.left, 100), box.width - 100) + "px";
    t.style.top = Math.max(ev.clientY - box.top, 50) + "px";
    t.hidden = false;
  });
  $("wall").addEventListener("pointerleave", function () { $("wall-tip").hidden = true; });

  // ---- distance of every make, by season
  function curryMean() {
    if (!R) return null;
    var s = R.shots, sum = 0, n = 0;
    for (var i = 0; i < s.d.length; i++) if ((s.f[i] & 3) === 1 && s.x[i] !== R.no_location) { sum += Math.hypot(s.x[i], s.y[i]) / 10; n++; }
    return n ? { mean: sum / n, n: n } : null;
  }
  function seasonsChart() {
    var host = $("seasons"), width = Math.max(320, host.clientWidth), height = Math.round(Math.min(380, Math.max(260, width * 0.32)));
    var m = { t: 22, r: 8, b: 46, l: 38 }, bySeason = D.seasons.map(function () { return []; }), all = [];
    order.forEach(function (i) { if (made(i)) { var ft = feet(i); bySeason[S.s[i]].push(ft); all.push(ft); } });
    var x = d3.scaleBand().domain(d3.range(D.seasons.length)).range([m.l, width - m.r]).paddingInner(0.16);
    var y = d3.scaleLinear().domain([0, 28]).range([height - m.b, m.t]).clamp(true);
    host.textContent = "";
    var svg = d3.select(host).append("svg").attr("viewBox", "0 0 " + width + " " + height).attr("role", "img")
      .attr("aria-label", "Distance of each made shot, by season. The marks stay within a few feet of the basket in every season.");
    [0, 5, 10, 15, 20, 25].forEach(function (t) {
      svg.append("line").attr("x1", m.l).attr("x2", width - m.r).attr("y1", y(t)).attr("y2", y(t)).attr("stroke", "rgba(170,195,235,0.14)");
      svg.append("text").attr("x", m.l - 8).attr("y", y(t) + 4).attr("text-anchor", "end").text(t + " ft");
    });
    function across(value, color, label) {
      svg.append("line").attr("x1", m.l).attr("x2", width - m.r).attr("y1", y(value)).attr("y2", y(value)).attr("stroke", color).attr("stroke-width", 1.5).attr("stroke-dasharray", "6 5");
      svg.append("text").attr("x", width - m.r).attr("y", y(value) - 6).attr("text-anchor", "end").style("fill", color).text(label);
    }
    across(23.75, "rgba(170,195,235,0.7)", "The three-point line");
    var curry = curryMean();
    if (curry) across(curry.mean, "rgb(" + GOLD + ")", "Curry's average made three, " + curry.mean.toFixed(1) + " ft");
    var marks = [];
    bySeason.forEach(function (list, s) { list.forEach(function (ft) { marks.push([s, ft]); }); });
    svg.append("g").selectAll("rect").data(marks).join("rect")
      .attr("x", function (d) { return x(d[0]); }).attr("width", x.bandwidth())
      .attr("y", function (d) { return y(d[1]) - 1; }).attr("height", 2)
      .attr("fill", "rgb(" + HOT + ")").attr("opacity", function (d) { return Math.max(0.07, Math.min(0.5, 22 / Math.max(bySeason[d[0]].length, 1))); });
    var narrow = x.bandwidth() < 40;
    bySeason.forEach(function (list, s) {
      svg.append("text").attr("x", x(s) + x.bandwidth() / 2).attr("y", height - m.b + 18).attr("text-anchor", "middle").text(narrow ? "’" + D.seasons[s].slice(2, 4) : D.seasons[s]);
      if (!list.length) return;
      var mean = d3.mean(list);
      svg.append("line").attr("x1", x(s)).attr("x2", x(s) + x.bandwidth()).attr("y1", y(mean)).attr("y2", y(mean)).attr("stroke", "#fff").attr("stroke-width", 2);
      if (!narrow) svg.append("text").attr("class", "mean").attr("x", x(s) + x.bandwidth() / 2).attr("y", height - m.b + 36).attr("text-anchor", "middle").text(mean.toFixed(1));
    });
    var within = function (ft) { return all.filter(function (d) { return d <= ft; }).length; };
    $("back-note").innerHTML = all.length
      ? "Each mark is a made shot, placed by how far from the basket it was taken. The white line is that season's average. Over fifteen seasons his average make came from <b>" + d3.mean(all).toFixed(1) +
        " feet</b>. <b>" + (100 * within(5) / all.length).toFixed(0) + "%</b> came from 5 feet or closer and <b>" + (100 * within(10) / all.length).toFixed(0) + "%</b> from 10 or closer. The longest was <b>" + d3.max(all).toFixed(0) + " feet</b>."
      : "";
  }

  // ---- both players on one court
  function both() {
    var c = $("both");
    if (!R) { $("pair").hidden = true; return; }
    var width = c.parentNode.clientWidth, dpr = Math.min(window.devicePixelRatio || 1, 2), view = FAR;
    var k = width / 500, height = Math.round((view.y1 - view.y0) * k), g = c.getContext("2d");
    c.width = Math.round(width * dpr); c.height = Math.round(height * dpr); c.style.height = height + "px";
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    var bx = function (x) { return (x + 250) * k; }, by = function (y) { return height - (y - view.y0) * k; };
    courtLines(g, bx, by, k, view);
    var r = Math.max(2.3, k * 2.25), gold = glow(GOLD, r, "rgba(255,236,170,1)"), hot = glow(HOT, r, "rgba(244,238,255,1)");
    var s = R.shots, curryMade = 0, curryFeet = 0, i;
    g.globalCompositeOperation = "lighter";
    g.globalAlpha = 0.62;
    for (i = 0; i < s.d.length; i++) {
      if ((s.f[i] & 3) !== 1) continue;                 // made, regular season
      curryMade++;
      if (s.x[i] === R.no_location) continue;
      curryFeet += Math.hypot(s.x[i], s.y[i]) / 10;
      if (s.y[i] <= view.y1) g.drawImage(gold, bx(s.x[i]) - r, by(s.y[i]) - r, r * 2, r * 2);
    }
    var shaqMade = 0, shaqFeet = 0;
    g.globalAlpha = 0.3;
    for (i = 0; i < N; i++) {
      if ((S.f[i] & 3) !== 1) continue;
      shaqMade++; shaqFeet += feet(i);
      if (S.y[i] <= view.y1) g.drawImage(hot, bx(S.x[i]) - r, by(S.y[i]) - r, r * 2, r * 2);
    }
    $("pair-note").innerHTML = "The same court, both players, regular season. <b>Stephen Curry</b>: " + comma(curryMade) + " made threes, from " + (curryFeet / curryMade).toFixed(1) +
      " feet on average. <b>Shaquille O'Neal</b>: " + comma(shaqMade) + " made shots since 1996, from " + (shaqFeet / shaqMade).toFixed(1) + " feet on average. Two ways to break a defense, and they barely touch.";
  }

  // ---- start
  var R0 = D.totals.regular, P0 = D.totals.playoffs;
  $("credit-counts").textContent = comma(R0.taken) + " regular-season shots and " + comma(P0.taken) + " in the playoffs, " + D.seasons[0] + " through " + D.seasons[D.seasons.length - 1] +
    ". Distances are measured from the recorded location. In the free-throw wall only each season's totals are known, so makes are spread evenly through the season.";
  $("poster-line").textContent = comma(R0.made) + " made of " + comma(R0.taken) + " in the regular season.";

  size(); refilter(); wall(); both();
  var resizeTimer = 0, lastWidth = canvas.parentNode.clientWidth;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
      if (canvas.parentNode.clientWidth === lastWidth) return;
      lastWidth = canvas.parentNode.clientWidth;
      size(); seasonsChart(); wall(); both();
    }, 120);
  });
  window.PAINT_READY = true;
})();
