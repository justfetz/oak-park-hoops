// Ask the data: search the questions already answered from the warehouse.
// This page does not send what you type anywhere. Live answers come later.
(function () {
  "use strict";
  var data = window.OPH && window.OPH.answers;
  var list = document.getElementById("answers");
  var box = document.getElementById("ask-input");
  var empty = document.getElementById("ask-empty");
  var count = document.getElementById("ask-count");
  if (!data || !list) return;

  var SKIP = " a an the of to in on at by for with and or is are was do does did which what who how that than then from their they them it its be can against per ";

  function words(text) {
    return text.toLowerCase().replace(/[^a-z0-9% ]+/g, " ").split(/\s+/).filter(function (w) {
      return w && SKIP.indexOf(" " + w + " ") === -1;
    });
  }
  function fmt(value, col) {
    if (typeof value !== "number") return String(value);
    if (col.percent) return value.toFixed(1) + "%";
    if (col.key === "correlation") return value.toFixed(2);
    return Number.isInteger(value) ? String(value) : value.toFixed(1);
  }
  function make(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  var asOf = new Date(data.asOf + "T12:00:00").toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });

  var entries = data.questions.map(function (q) {
    var d = make("details", "q");
    d.id = q.id;
    d.appendChild(make("summary", "", q.question));
    var body = make("div", "q-body");
    body.appendChild(make("p", "q-answer", q.answer));

    var scroll = make("div", "scroll"), table = make("table", "ledger");
    var head = table.createTHead().insertRow();
    q.columns.forEach(function (c) { var th = make("th", "", c.label); th.scope = "col"; head.appendChild(th); });
    var tb = table.createTBody();
    q.rows.forEach(function (r) {
      var tr = tb.insertRow();
      if (r[0] === "Chicago Bulls") tr.className = "is-flag";
      r.forEach(function (v, i) { tr.insertCell().textContent = fmt(v, q.columns[i]); });
    });
    scroll.appendChild(table);
    body.appendChild(scroll);

    var sql = make("details", "sql");
    sql.appendChild(make("summary", "", "Show the query"));
    sql.appendChild(make("pre", "", q.sql));
    body.appendChild(sql);
    body.appendChild(make("p", "note", "Through games of " + asOf + ". " +
      data.sources.map(function (s) { return s.name + ": " + s.covers; }).join(". ") + "."));
    d.appendChild(body);
    list.appendChild(d);
    return { q: q, node: d, hay: " " + words(q.question + " " + q.tags + " " + q.answer).join(" ") + " " };
  });

  function filter() {
    var terms = words(box ? box.value : ""), shown = 0;
    var scored = entries.map(function (e) {
      var score = 0;
      terms.forEach(function (t) { if (e.hay.indexOf(" " + t) !== -1) score++; });
      return { e: e, score: score };
    });
    if (terms.length) scored.sort(function (a, b) { return b.score - a.score; });
    scored.forEach(function (s) {
      var on = !terms.length || s.score > 0;
      s.e.node.hidden = !on;
      if (on) { shown++; list.appendChild(s.e.node); }
    });
    if (!terms.length) entries.forEach(function (e) { list.appendChild(e.node); });
    if (empty) empty.hidden = shown > 0;
    if (count) {
      count.textContent = terms.length
        ? shown + " of " + entries.length + " answered questions match."
        : entries.length + " answered questions.";
    }
  }
  if (box) box.addEventListener("input", filter);
  filter();

  function openFromHash() {
    var id = decodeURIComponent(location.hash.slice(1));
    var hit = entries.filter(function (e) { return e.q.id === id; })[0];
    if (!hit) return;
    hit.node.hidden = false;
    hit.node.open = true;
    hit.node.scrollIntoView({ block: "start" });
  }
  window.addEventListener("hashchange", openFromHash);
  openFromHash();

  // Scorecard
  function set(id, text) { var n = document.getElementById(id); if (n) n.textContent = text; }
  set("score-answered", String(entries.length));
  set("score-tables", "1");
  set("score-golden", data.goldenChecks.run + " of " + data.goldenChecks.planned);
  set("score-asof", asOf);
  set("score-rows", String(data.tableRows));
})();
