// Range: every three Stephen Curry has taken, drawn where he took it.
// Reads window.RANGE_DATA (written by pipeline/build_threes.py). Court units are
// tenths of a foot from the center of the basket.
(function () {
  "use strict";
  var D = window.RANGE_DATA, d3 = window.d3;
  if (!D || !d3) return;

  var S = D.shots, N = S.d.length, NOLOC = D.no_location;
  var TEAM = {
    ATL: "Atlanta", BKN: "Brooklyn", BOS: "Boston", CHA: "Charlotte", CHI: "Chicago", CLE: "Cleveland", DAL: "Dallas", DEN: "Denver",
    DET: "Detroit", GSW: "Golden State", HOU: "Houston", IND: "Indiana", LAC: "L.A. Clippers", LAL: "L.A. Lakers", MEM: "Memphis",
    MIA: "Miami", MIL: "Milwaukee", MIN: "Minnesota", NOP: "New Orleans", NYK: "New York", OKC: "Oklahoma City", ORL: "Orlando",
    PHI: "Philadelphia", PHX: "Phoenix", POR: "Portland", SAC: "Sacramento", SAS: "San Antonio", TOR: "Toronto", UTA: "Utah", WAS: "Washington"
  };
  var Y0 = -52.5, Y1 = 470;                 // baseline to just past midcourt
  var GOLD = "255,199,44", MISS = "rgba(94,134,214,0.42)", LINE = "rgba(170,195,235,0.26)";
  var POSTER = /[?&]poster\b/.test(location.search);
  if (POSTER) document.body.classList.add("poster");

  var first = new Date(D.first_day + "T00:00:00Z");
  var longDate = d3.utcFormat("%b %-d, %Y"), comma = d3.format(",");
  function when(i) { return new Date(first.getTime() + S.d[i] * 864e5); }
  function made(i) { return (S.f[i] & 1) === 1; }
  function playoff(i) { return (S.f[i] & 2) === 2; }
  function home(i) { return (S.f[i] & 4) === 4; }
  function team(i) { return TEAM[D.teams[S.o[i]]] || D.teams[S.o[i]]; }
  function $(id) { return document.getElementById(id); }
  // Feet from the basket, measured from the recorded location; the NBA's whole-foot figure if there is none.
  function feet(i) { return S.x[i] !== NOLOC ? Math.hypot(S.x[i], S.y[i]) / 10 : S.ft[i]; }

  var state = { mode: "regular", team: -1, k: 0, misses: false, lines: true, playing: false, pulse: -1 };
  var order = [], cum = [0];                // shots in the current view, in order; running makes
  var canvas = $("court"), ctx = canvas.getContext("2d"), scrub = $("scrub"), tip = $("tip");
  var W = 0, H = 0, scale = 1, sprite = null, spriteR = 4, finder = null, finderPos = [];

  function px(x) { return (x + 250) * scale; }
  function py(y) { return H - (y - Y0) * scale; }
  function drawn(i) { return S.x[i] !== NOLOC && S.y[i] <= Y1; }

  // ---- what is in view
  function refilter(keepK) {
    order = [];
    for (var i = 0; i < N; i++) {
      var p = playoff(i);
      if ((state.mode === "regular" && p) || (state.mode === "playoffs" && !p)) continue;
      if (state.team >= 0 && S.o[i] !== state.team) continue;
      order.push(i);
    }
    cum = new Array(order.length + 1);
    cum[0] = 0;
    for (var n = 0; n < order.length; n++) cum[n + 1] = cum[n] + (made(order[n]) ? 1 : 0);
    scrub.max = order.length;
    state.k = keepK == null ? order.length : Math.min(keepK, order.length);
    scrub.value = state.k;
    buildFinder();
    draw();
    seasonsChart();
    filterNote();
  }

  // ---- the court
  function court() {
    ctx.save();
    ctx.strokeStyle = LINE;
    ctx.lineWidth = Math.max(1, scale * 0.9);
    ctx.beginPath();
    ctx.moveTo(px(-250), py(Y1)); ctx.lineTo(px(-250), py(Y0)); ctx.lineTo(px(250), py(Y0)); ctx.lineTo(px(250), py(Y1));   // sidelines, baseline
    ctx.moveTo(px(-250), py(417.5)); ctx.lineTo(px(250), py(417.5));                                                        // midcourt
    ctx.moveTo(px(-80), py(Y0)); ctx.lineTo(px(-80), py(137.5)); ctx.lineTo(px(80), py(137.5)); ctx.lineTo(px(80), py(Y0));  // lane
    ctx.moveTo(px(-30), py(-12.5)); ctx.lineTo(px(30), py(-12.5));                                                           // backboard
    ctx.moveTo(px(-220), py(Y0)); ctx.lineTo(px(-220), py(89.5));                                                            // corner threes
    ctx.moveTo(px(220), py(Y0)); ctx.lineTo(px(220), py(89.5));
    ctx.stroke();
    var corner = Math.atan2(89.5, 220);
    ctx.beginPath(); ctx.arc(px(0), py(0), 237.5 * scale, -corner, -(Math.PI - corner), true); ctx.stroke();                // the arc
    ctx.beginPath(); ctx.arc(px(0), py(0), 7.5 * scale, 0, Math.PI * 2); ctx.stroke();                                      // rim
    ctx.beginPath(); ctx.arc(px(0), py(137.5), 60 * scale, 0, Math.PI * 2); ctx.stroke();                                   // free-throw circle
    ctx.beginPath(); ctx.arc(px(0), py(417.5), 60 * scale, 0, Math.PI * 2); ctx.stroke();                                   // center circle
    ctx.restore();
  }

  function makeSprite() {
    spriteR = Math.max(2.3, scale * 2.25);
    var size = Math.ceil(spriteR * 2 * 2);
    sprite = document.createElement("canvas");
    sprite.width = sprite.height = size;
    var g = sprite.getContext("2d"), c = size / 2;
    var grad = g.createRadialGradient(c, c, 0, c, c, c);
    grad.addColorStop(0, "rgba(255,236,170,1)");
    grad.addColorStop(0.28, "rgba(" + GOLD + ",0.85)");
    grad.addColorStop(1, "rgba(" + GOLD + ",0)");
    g.fillStyle = grad;
    g.fillRect(0, 0, size, size);
  }

  function draw() {
    var k = state.k, n, i;
    ctx.globalCompositeOperation = "source-over";
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, W, H);
    if (state.lines) court();
    if (state.misses) {
      ctx.fillStyle = MISS;
      var m = Math.max(1.6, scale * 1.5);
      for (n = 0; n < k; n++) { i = order[n]; if (!made(i) && drawn(i)) ctx.fillRect(px(S.x[i]) - m / 2, py(S.y[i]) - m / 2, m, m); }
    }
    ctx.globalCompositeOperation = "lighter";
    ctx.globalAlpha = order.length > 2500 ? 0.62 : 0.9;
    for (n = 0; n < k; n++) { i = order[n]; if (made(i) && drawn(i)) ctx.drawImage(sprite, px(S.x[i]) - spriteR, py(S.y[i]) - spriteR, spriteR * 2, spriteR * 2); }
    if (state.playing) {                    // the newest makes burn brighter for a moment
      ctx.globalAlpha = 1;
      for (n = Math.max(0, k - 14); n < k; n++) { i = order[n]; if (made(i) && drawn(i)) ctx.drawImage(sprite, px(S.x[i]) - spriteR * 2, py(S.y[i]) - spriteR * 2, spriteR * 4, spriteR * 4); }
    }
    ctx.globalCompositeOperation = "source-over";
    ctx.globalAlpha = 1;
    if (state.pulse >= 0 && state.pulse < k && drawn(order[state.pulse])) {
      i = order[state.pulse];
      ctx.strokeStyle = "#fff"; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(px(S.x[i]), py(S.y[i]), Math.max(9, scale * 9), 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.arc(px(S.x[i]), py(S.y[i]), Math.max(16, scale * 16), 0, Math.PI * 2); ctx.globalAlpha = 0.45; ctx.stroke(); ctx.globalAlpha = 1;
    }
    count();
  }

  function count() {
    var k = state.k, makes = cum[k];
    $("made").textContent = comma(makes);
    $("taken").textContent = "made of " + comma(k) + (k ? "  ·  " + (100 * makes / k).toFixed(1) + "%" : "");
    $("when").textContent = k ? (k === order.length ? "through " : "") + longDate(when(order[k - 1])) + (state.mode === "both" ? ", playoffs included" : state.mode === "playoffs" ? ", playoffs" : ", regular season") : "October 2009";
  }

  function size() {
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    W = canvas.parentNode.clientWidth;
    scale = W / 500;
    H = Math.round((Y1 - Y0) * scale);
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    canvas.style.height = H + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    makeSprite();
    buildFinder();
    draw();
  }

  // ---- hover: the nearest shot on screen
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
  function describe(n) {
    var i = order[n], parts = [longDate(when(i)), (home(i) ? "vs " : "at ") + team(i), S.ft[i] >= 0 ? S.ft[i] + " ft" : "", "Q" + (S.q[i] > 4 ? "OT" : S.q[i])];
    var head = made(i) ? (state.mode === "regular" && state.team < 0 ? "No. " + comma(cum[n + 1]) : "Made") : "Missed";
    return "<b>" + head + "</b><br>" + parts.filter(Boolean).join(" · ") + (playoff(i) ? " · playoffs" : "");
  }
  canvas.addEventListener("pointermove", function (ev) {
    if (!finder) return;
    var box = canvas.getBoundingClientRect(), x = ev.clientX - box.left, y = ev.clientY - box.top;
    var at = finder.d.find(x, y), p = finder.pts[at], n = finderPos[at];
    if (n >= state.k || Math.hypot(p[0] - x, p[1] - y) > 22) { tip.hidden = true; return; }
    tip.innerHTML = describe(n);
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
    state.playing = true; state.pulse = -1; tip.hidden = true;
    $("play").textContent = "Pause";
    var perFrame = Math.max(1, order.length / (26 * 60));
    (function tick() {
      state.k = Math.min(order.length, Math.ceil(state.k + perFrame));
      scrub.value = state.k;
      draw();
      if (state.k >= order.length) { stop(); return; }
      raf = requestAnimationFrame(tick);
    })();
  }
  $("play").addEventListener("click", function () { state.playing ? stop() : play(); });
  scrub.addEventListener("input", function () { if (state.playing) stop(); state.pulse = -1; state.k = +scrub.value; draw(); });
  $("misses").addEventListener("change", function () { state.misses = this.checked; buildFinder(); draw(); });
  $("lines").addEventListener("change", function () { state.lines = this.checked; draw(); });
  Array.prototype.forEach.call(document.querySelectorAll("[data-mode]"), function (button) {
    button.addEventListener("click", function () {
      if (state.playing) stop();
      state.mode = button.getAttribute("data-mode"); state.pulse = -1;
      Array.prototype.forEach.call(document.querySelectorAll("[data-mode]"), function (b) { b.setAttribute("aria-pressed", b === button ? "true" : "false"); });
      refilter(); teamsGrid(); marks();
    });
  });

  // ---- moments
  function marks() {
    var host = $("marks");
    host.textContent = "";
    if (state.mode !== "regular" || state.team >= 0) return;
    var wanted = [[1, "The first"], [1000, ""], [2000, ""], [2974, "The record"], [3000, ""], [4000, ""], [cum[order.length], "Most recent"]];
    wanted.forEach(function (w) {
      var n = cum.indexOf(w[0]);            // position just after the make that reached this count
      if (n < 1 || (w[1] === "Most recent" && w[0] % 1000 === 0)) return;
      var i = order[n - 1], b = document.createElement("button");
      b.type = "button";
      b.innerHTML = "<b>No. " + comma(w[0]) + "</b>" + (w[1] ? w[1] + " · " : "") + longDate(when(i)) + " · " + (home(i) ? "vs " : "at ") + team(i);
      b.addEventListener("click", function () {
        if (state.playing) stop();
        state.k = n; state.pulse = n - 1; scrub.value = n; draw();
        $("stage").scrollIntoView({ behavior: "smooth", block: "center" });
      });
      host.appendChild(b);
    });
  }

  // ---- one opponent at a time
  function filterNote() {
    var note = $("filter");
    note.hidden = state.team < 0;
    if (state.team >= 0) note.querySelector("b").textContent = TEAM[D.teams[state.team]];
  }
  $("filter").querySelector("button").addEventListener("click", function () { state.team = -1; state.pulse = -1; refilter(); marks(); });

  function teamsGrid() {
    var host = $("teams"), stats = D.teams.map(function (code, t) { return { t: t, code: code, made: 0, taken: 0, shots: [] }; });
    for (var i = 0; i < N; i++) {
      var p = playoff(i);
      if ((state.mode === "regular" && p) || (state.mode === "playoffs" && !p)) continue;
      var s = stats[S.o[i]];
      s.taken++;
      if (made(i)) { s.made++; if (S.x[i] !== NOLOC && S.y[i] <= 330) s.shots.push(i); }
    }
    stats = stats.filter(function (s) { return s.taken; }).sort(state.byPct
      ? function (a, b) { return b.made / b.taken - a.made / a.taken; }
      : function (a, b) { return b.made - a.made || b.taken - a.taken; });
    var most = stats.length ? stats[0].made : 1;
    host.textContent = "";
    stats.forEach(function (s) {
      var b = document.createElement("button"), c = document.createElement("canvas");
      b.type = "button";
      b.setAttribute("aria-label", TEAM[s.code] + ": " + s.made + " made of " + s.taken + ". Show only these shots.");
      var w = 150, h = Math.round(w * (330 - Y0) / 500), dpr = 2, g = c.getContext("2d"), k = w / 500;
      c.width = w * dpr; c.height = h * dpr; g.scale(dpr, dpr);
      g.strokeStyle = "rgba(170,195,235,0.22)"; g.lineWidth = 0.8;
      var corner = Math.atan2(89.5, 220), cy = h - (0 - Y0) * k;
      g.beginPath(); g.moveTo((250 - 220) * k, h); g.lineTo((250 - 220) * k, h - (89.5 - Y0) * k); g.moveTo((250 + 220) * k, h); g.lineTo((250 + 220) * k, h - (89.5 - Y0) * k); g.stroke();
      g.beginPath(); g.arc(250 * k, cy, 237.5 * k, -corner, -(Math.PI - corner), true); g.stroke();
      g.globalCompositeOperation = "lighter"; g.fillStyle = "rgba(" + GOLD + ",0.62)";
      s.shots.forEach(function (i) { g.beginPath(); g.arc((S.x[i] + 250) * k, h - (S.y[i] - Y0) * k, 1.25, 0, Math.PI * 2); g.fill(); });
      b.appendChild(c);
      b.insertAdjacentHTML("beforeend", "<b>" + TEAM[s.code] + "</b><span><em>" + comma(s.made) + "</em> of " + comma(s.taken) + " · " + (100 * s.made / s.taken).toFixed(1) + "%</span><i style=\"width:" + (100 * s.made / most).toFixed(1) + "%\"></i>");
      b.addEventListener("click", function () {
        if (state.playing) stop();
        state.team = s.t; state.pulse = -1; refilter(); marks();
        $("stage").scrollIntoView({ behavior: "smooth", block: "start" });
      });
      host.appendChild(b);
    });
  }

  Array.prototype.forEach.call(document.querySelectorAll("[data-order]"), function (button) {
    button.addEventListener("click", function () {
      state.byPct = button.getAttribute("data-order") === "pct";
      Array.prototype.forEach.call(document.querySelectorAll("[data-order]"), function (b) { b.setAttribute("aria-pressed", b === button ? "true" : "false"); });
      teamsGrid();
    });
  });

  // ---- distance by season
  function seasonsChart() {
    var host = $("seasons"), width = Math.max(320, host.clientWidth), height = Math.round(Math.min(360, Math.max(240, width * 0.3)));
    var m = { t: 18, r: 8, b: 46, l: 38 }, bySeason = D.seasons.map(function () { return []; }), deep = 0, makes = 0;
    order.forEach(function (i) { var ft = feet(i); if (made(i) && ft >= 0) { bySeason[S.s[i]].push(ft); makes++; if (ft >= 30) deep++; } });
    var x = d3.scaleBand().domain(d3.range(D.seasons.length)).range([m.l, width - m.r]).paddingInner(0.16);
    var y = d3.scaleLinear().domain([22, 38]).range([height - m.b, m.t]).clamp(true);
    host.textContent = "";
    var svg = d3.select(host).append("svg").attr("viewBox", "0 0 " + width + " " + height).attr("role", "img")
      .attr("aria-label", "Distance of each made three, by season. The marks climb higher in later seasons.");
    [22, 26, 30, 34, 38].forEach(function (t) {
      svg.append("line").attr("x1", m.l).attr("x2", width - m.r).attr("y1", y(t)).attr("y2", y(t)).attr("stroke", "rgba(170,195,235,0.14)");
      svg.append("text").attr("x", m.l - 8).attr("y", y(t) + 4).attr("text-anchor", "end").text(t + (t === 38 ? "+" : "") + " ft");
    });
    var marks = [];
    bySeason.forEach(function (list, s) { list.forEach(function (ft) { marks.push([s, ft]); }); });
    svg.append("g").selectAll("rect").data(marks).join("rect")
      .attr("x", function (d) { return x(d[0]); }).attr("width", x.bandwidth())
      .attr("y", function (d) { return y(d[1]) - 1; }).attr("height", 2)
      .attr("fill", "rgb(" + GOLD + ")").attr("opacity", function (d) { return Math.max(0.16, Math.min(0.6, 40 / Math.max(bySeason[d[0]].length, 1))); });
    var narrow = x.bandwidth() < 34;
    bySeason.forEach(function (list, s) {
      var label = svg.append("text").attr("x", x(s) + x.bandwidth() / 2).attr("y", height - m.b + 18).attr("text-anchor", "middle");
      label.text(narrow ? "’" + D.seasons[s].slice(2, 4) : D.seasons[s]);
      if (!list.length) return;
      var mean = d3.mean(list);
      svg.append("line").attr("x1", x(s)).attr("x2", x(s) + x.bandwidth()).attr("y1", y(mean)).attr("y2", y(mean)).attr("stroke", "#fff").attr("stroke-width", 2);
      if (!narrow) svg.append("text").attr("class", "mean").attr("x", x(s) + x.bandwidth() / 2).attr("y", height - m.b + 36).attr("text-anchor", "middle").text(mean.toFixed(1));
    });
    var firstSeason = bySeason.findIndex(function (l) { return l.length >= 20; }), lastSeason = bySeason.length - 1;
    while (lastSeason > 0 && bySeason[lastSeason].length < 20) lastSeason--;
    $("back-note").innerHTML = makes && firstSeason >= 0 && lastSeason > firstSeason
      ? "Each gold mark is a made three, placed by how far from the basket it was taken. The white line is that season's average. In " + D.seasons[firstSeason] + " his average made three came from <b>" +
        d3.mean(bySeason[firstSeason]).toFixed(1) + " feet</b>. In " + D.seasons[lastSeason] + " it was <b>" + d3.mean(bySeason[lastSeason]).toFixed(1) + " feet</b>. <b>" + comma(deep) + "</b> of them went in from 30 feet or more."
      : "Each gold mark is a made three, placed by how far out it was.";
  }

  // ---- start
  var far = 0, lost = 0;
  for (var i = 0; i < N; i++) { if (S.x[i] === NOLOC) lost++; else if (S.y[i] > Y1) far++; }
  var R = D.totals.regular, P = D.totals.playoffs;
  $("credit-counts").textContent = comma(R.taken) + " regular-season threes and " + comma(P.taken) + " in the playoffs, through " + longDate(new Date(D.through + "T00:00:00Z")) + ". " +
    far + " heaves from deep in the backcourt are counted but not drawn, and " + lost + " attempts have no recorded location. Distances are measured from the recorded location.";
  $("poster-line").textContent = comma(R.made) + " made of " + comma(R.taken) + " in the regular season, October 2009 through " + longDate(new Date(D.through + "T00:00:00Z")) + ".";

  size();
  refilter();
  teamsGrid();
  marks();
  var resizeTimer = 0, lastWidth = canvas.parentNode.clientWidth;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
      if (canvas.parentNode.clientWidth === lastWidth) return;
      lastWidth = canvas.parentNode.clientWidth;
      size(); seasonsChart();
    }, 120);
  });
  window.RANGE_READY = true;
})();
