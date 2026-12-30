// On-floor and off-floor chart. Positions two marks per row on a shared scale.
// The values are read from the page's own text, so the chart cannot disagree with it.
(function () {
  "use strict";
  function each(list, fn) { Array.prototype.forEach.call(list, fn); }

  each(document.querySelectorAll(".dumbbell"), function (chart) {
    var min = parseFloat(chart.getAttribute("data-min"));
    var max = parseFloat(chart.getAttribute("data-max"));
    var unit = chart.getAttribute("data-unit") || "";
    var ref = parseFloat(chart.getAttribute("data-ref"));
    function at(value) { return (value - min) / (max - min) * 100; }
    function span(className, parent, text) {
      var node = document.createElement("span");
      node.className = className;
      if (text != null) node.textContent = text;
      parent.appendChild(node);
      return node;
    }

    each(chart.querySelectorAll(".db-row:not(.db-axis)"), function (row) {
      var track = row.querySelector(".db-track");
      var on = parseFloat(row.querySelector(".db-val.is-on b").textContent);
      var off = parseFloat(row.querySelector(".db-val.is-off b").textContent);
      if (isNaN(on) || isNaN(off)) return;
      var line = row.querySelector(".db-line");
      line.style.left = at(Math.min(on, off)) + "%";
      line.style.width = Math.abs(at(on) - at(off)) + "%";
      [["on", on, off], ["off", off, on]].forEach(function (item) {
        var x = at(item[1]) + "%";
        row.querySelector(".db-dot.is-" + item[0]).style.left = x;
        var label = row.querySelector(".db-val.is-" + item[0]);
        label.style.left = x;
        label.classList.add(item[1] < item[2] ? "is-low" : "is-high");
      });
      if (!isNaN(ref)) span("db-ref", track).style.left = at(ref) + "%";
      row.classList.add("is-drawn");
    });

    var axis = chart.querySelector(".db-axis .db-track");
    if (!axis) return;
    (chart.getAttribute("data-ticks") || "").split(",").forEach(function (tick) {
      if (tick === "") return;
      span("db-tick", axis, tick + unit).style.left = at(parseFloat(tick)) + "%";
    });
  });
})();
