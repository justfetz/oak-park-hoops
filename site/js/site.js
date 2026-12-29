// Small page behaviors. Everything here reads the static files in data/; nothing calls a server.
(function () {
  "use strict";
  var OPH = window.OPH || {};
  var NAMED = { "San Antonio Spurs": "San Antonio", "Minnesota Timberwolves": "Minnesota", "Boston Celtics": "Boston" };

  function each(selector, fn) { Array.prototype.forEach.call(document.querySelectorAll(selector), fn); }

  // Plots and tables
  each("[data-oph-scatter]", function (host) {
    if (!OPH.scatter) return;
    OPH.scatter(host, {
      flag: "Chicago Bulls", flagLabel: "Chicago", named: NAMED,
      label: "Scatter plot of 30 NBA defenses: share of opponent shots from three against share at the rim. " +
             "Chicago allows the smallest share from three and the largest share at the rim."
    });
  });
  each("[data-oph-table]", function (host) {
    if (!OPH.teamTable) return;
    var list = host.getAttribute("data-oph-table");
    OPH.teamTable(host, { flag: "Chicago Bulls", teams: list === "all" ? null : list.split("|") });
  });

  // Answered questions on the home page
  var answers = OPH.answers;
  each("[data-oph-count]", function (node) { if (answers) node.textContent = answers.questions.length; });
  each("[data-oph-questions]", function (list) {
    if (!answers) return;
    var take = parseInt(list.getAttribute("data-oph-questions"), 10) || 4;
    var base = list.getAttribute("data-href") || "ask.html";
    list.textContent = "";
    answers.questions.slice(0, take).forEach(function (q) {
      var li = document.createElement("li"), a = document.createElement("a"), p = document.createElement("p");
      a.href = base + "#" + q.id;
      a.textContent = q.question;
      p.textContent = q.answer;
      li.appendChild(a); li.appendChild(p); list.appendChild(li);
    });
  });

  // Filter buttons (drill library)
  each("[data-filter-for]", function (bar) {
    var items = document.querySelectorAll(bar.getAttribute("data-filter-for") + " > li");
    bar.addEventListener("click", function (ev) {
      var button = ev.target.closest("button");
      if (!button) return;
      var want = button.getAttribute("data-filter");
      each("#" + bar.id + " button", function (b) { b.setAttribute("aria-pressed", b === button ? "true" : "false"); });
      Array.prototype.forEach.call(items, function (li) {
        li.hidden = want !== "all" && (" " + li.getAttribute("data-tags") + " ").indexOf(" " + want + " ") === -1;
      });
    });
  });
})();
