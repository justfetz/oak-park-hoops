// Shot-profile scatter: one dot per defense, one team flagged, the rest as context.
// Reads window.OPH.defense (published by pipeline/publish_site_data.py).
(function () {
  "use strict";
  var NS = "http://www.w3.org/2000/svg";

  function el(name, attrs, parent, text) {
    var n = document.createElementNS(NS, name);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (text != null) n.textContent = text;
    if (parent) parent.appendChild(n);
    return n;
  }
  function overlaps(a, b) {
    return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
  }

  function teamsFrom(data) {
    var i = {};
    data.columns.forEach(function (c, n) { i[c] = n; });
    return data.teams.map(function (r) {
      return {
        team: r[i.team], rating: r[i.defRating], rank: r[i.defRank], three: r[i.threeShare],
        rim: r[i.rimShare], rimFg: r[i.rimFgPct], paint: r[i.paintPoints]
      };
    });
  }

  function scatter(host, opts) {
    var data = window.OPH && window.OPH.defense;
    if (!host || !data) return;
    var teams = teamsFrom(data);
    var named = opts.named || {};
    var X = [37, 50], Y = [16, 33];
    var tip = document.createElement("div");
    tip.className = "tip";
    tip.hidden = true;

    function kind(t) { return t.team === opts.flag ? "is-flag" : named[t.team] ? "is-named" : ""; }

    function draw() {
      var w = Math.max(280, Math.floor(host.clientWidth));
      var h = Math.round(Math.min(520, Math.max(310, w * 0.74)));
      var m = { l: 44, r: 16, t: 34, b: 44 };
      host.textContent = "";
      var svg = el("svg", { viewBox: "0 0 " + w + " " + h, width: w, height: h, role: "img", "aria-label": opts.label }, host);
      function sx(v) { return m.l + (v - X[0]) / (X[1] - X[0]) * (w - m.l - m.r); }
      function sy(v) { return h - m.b - (v - Y[0]) / (Y[1] - Y[0]) * (h - m.t - m.b); }

      var v, fixed = [];
      for (v = 38; v <= 50; v += (w < 440 ? 4 : 2)) {
        el("line", { class: "c-grid", x1: sx(v), x2: sx(v), y1: m.t, y2: h - m.b }, svg);
        el("text", { class: "c-tick", x: sx(v), y: h - m.b + 17, "text-anchor": "middle" }, svg, v + "%");
      }
      for (v = 16; v <= 32; v += 4) {
        el("line", { class: "c-grid", x1: m.l, x2: w - m.r, y1: sy(v), y2: sy(v) }, svg);
        fixed.push(el("text", { class: "c-tick", x: m.l - 8, y: sy(v) + 4, "text-anchor": "end" }, svg, v + "%"));
      }
      el("text", { class: "c-axis", x: 0, y: 14 }, svg, "Share of opponent shots at the rim");
      el("text", { class: "c-axis", x: w - m.r, y: h - 6, "text-anchor": "end" }, svg, "Share of opponent shots from three");

      var ax = sx(data.average.threeShare), ay = sy(data.average.rimShare);
      el("line", { class: "c-avg", x1: ax, x2: ax, y1: m.t, y2: h - m.b }, svg);
      el("line", { class: "c-avg", x1: m.l, x2: w - m.r, y1: ay, y2: ay }, svg);
      fixed.push(el("text", { class: "c-tick", x: ax + 5, y: m.t + 11 }, svg, "Average " + data.average.threeShare + "%"));
      fixed.push(el("text", { class: "c-tick", x: w - m.r, y: ay - 6, "text-anchor": "end" }, svg, "Average " + data.average.rimShare + "%"));

      // Context first, named next, the flagged team on top.
      var order = teams.slice().sort(function (a, b) {
        var rank = { "": 0, "is-named": 1, "is-flag": 2 };
        return rank[kind(a)] - rank[kind(b)];
      });
      var boxes = [];
      order.forEach(function (t) {
        var k = kind(t), r = k === "is-flag" ? 8 : k === "is-named" ? 5.5 : 5;
        t.cx = sx(t.three); t.cy = sy(t.rim); t.r = r;
        t.node = el("circle", { class: "c-dot " + k, cx: t.cx, cy: t.cy, r: r }, svg);
        boxes.push({ x: t.cx - r - 1, y: t.cy - r - 1, width: 2 * r + 2, height: 2 * r + 2, owner: t });
      });

      // Direct labels for the flagged and named teams only. Try eight positions around the dot
      // and keep the one that touches the fewest other marks and labels.
      fixed.forEach(function (node) { var fb = node.getBBox(); boxes.push({ x: fb.x, y: fb.y, width: fb.width, height: fb.height, owner: null }); });
      boxes.push({ x: m.l, y: ay - 2, width: w - m.l - m.r, height: 4, owner: null });   // average lines
      boxes.push({ x: ax - 2, y: m.t, width: 4, height: h - m.t - m.b, owner: null });
      var placed = [];
      order.filter(kind).reverse().forEach(function (t) {
        var k = kind(t), text = k === "is-flag" ? opts.flagLabel : named[t.team], g = t.r + 6, d = g * 0.75;
        var tries = [
          { x: t.cx + g, y: t.cy + 4.5, a: "start" }, { x: t.cx - g, y: t.cy + 4.5, a: "end" },
          { x: t.cx, y: t.cy - g - 2, a: "middle" }, { x: t.cx, y: t.cy + g + 11, a: "middle" },
          { x: t.cx + d, y: t.cy - d, a: "start" }, { x: t.cx + d, y: t.cy + d + 10, a: "start" },
          { x: t.cx - d, y: t.cy - d, a: "end" }, { x: t.cx - d, y: t.cy + d + 10, a: "end" }
        ];
        var label = el("text", { class: "c-label " + k }, svg, text), best = null;
        tries.forEach(function (p) {
          label.setAttribute("x", p.x); label.setAttribute("y", p.y); label.setAttribute("text-anchor", p.a);
          var b = label.getBBox();
          var cost = boxes.filter(function (o) { return o.owner !== t && overlaps(b, o); }).length +
                     placed.filter(function (o) { return overlaps(b, o); }).length +
                     (b.x >= 2 && b.x + b.width <= w - 2 && b.y >= m.t - 4 && b.y + b.height <= h - m.b + 2 ? 0 : 3);
          if (!best || cost < best.cost) best = { p: p, b: b, cost: cost };
        });
        label.setAttribute("x", best.p.x); label.setAttribute("y", best.p.y); label.setAttribute("text-anchor", best.p.a);
        placed.push(best.b);
      });

      // Hover: the nearest dot within reach, so nobody has to land on eight pixels.
      host.appendChild(tip);
      var hot = null;
      function show(ev) {
        var box = svg.getBoundingClientRect(), px = ev.clientX - box.left, py = ev.clientY - box.top, best = null, bd = 34 * 34;
        teams.forEach(function (t) {
          var d = (t.cx - px) * (t.cx - px) + (t.cy - py) * (t.cy - py);
          if (d < bd) { bd = d; best = t; }
        });
        if (hot && hot !== best) hot.node.classList.remove("is-hot");
        hot = best;
        if (!best) { tip.hidden = true; return; }
        best.node.classList.add("is-hot");
        tip.textContent = "";
        var name = document.createElement("b");
        name.textContent = best.team;
        tip.appendChild(name);
        tip.appendChild(document.createTextNode(best.three + "% of shots from three, " + best.rim + "% at the rim. Defensive rating " + best.rating + " (rank " + best.rank + ")."));
        tip.hidden = false;
        var left = Math.min(Math.max(0, best.cx + 14), w - tip.offsetWidth);
        var top = best.cy - tip.offsetHeight - 12;
        tip.style.left = left + "px";
        tip.style.top = (top < 0 ? best.cy + 16 : top) + "px";
      }
      svg.addEventListener("pointermove", show);
      svg.addEventListener("pointerdown", show);
      svg.addEventListener("pointerleave", function () {
        if (hot) hot.node.classList.remove("is-hot");
        hot = null; tip.hidden = true;
      });
    }

    draw();
    var last = host.clientWidth;
    if (window.ResizeObserver) {
      new ResizeObserver(function () {
        if (Math.abs(host.clientWidth - last) > 4) { last = host.clientWidth; draw(); }
      }).observe(host);
    }
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(draw);
  }

  // Table view of the same data: the accessible twin of the plot.
  function teamTable(host, opts) {
    var data = window.OPH && window.OPH.defense;
    if (!host || !data) return;
    var teams = teamsFrom(data);
    var rows = opts.teams
      ? opts.teams.map(function (name) { return teams.filter(function (t) { return t.team === name; })[0]; }).filter(Boolean)
      : teams.slice().sort(function (a, b) { return b.rim - a.rim; });
    var cols = [
      ["Team", function (t) { return t.team; }],
      ["Opp. shots from three", function (t) { return t.three.toFixed(1) + "%"; }],
      ["Opp. shots at the rim", function (t) { return t.rim.toFixed(1) + "%"; }],
      ["Opp. FG% at the rim", function (t) { return t.rimFg.toFixed(1) + "%"; }],
      ["Paint points / game", function (t) { return t.paint.toFixed(1); }],
      ["Def. rating", function (t) { return t.rating.toFixed(1); }],
      ["Rank", function (t) { return String(t.rank); }]
    ];
    var table = document.createElement("table");
    table.className = "ledger";
    var head = table.createTHead().insertRow();
    cols.forEach(function (c) { var th = document.createElement("th"); th.scope = "col"; th.textContent = c[0]; head.appendChild(th); });
    var body = table.createTBody();
    rows.forEach(function (t) {
      var tr = body.insertRow();
      if (t.team === opts.flag) tr.className = "is-flag";
      cols.forEach(function (c) { tr.insertCell().textContent = c[1](t); });
    });
    host.textContent = "";
    host.appendChild(table);
  }

  window.OPH = window.OPH || {};
  window.OPH.scatter = scatter;
  window.OPH.teamTable = teamTable;
})();
