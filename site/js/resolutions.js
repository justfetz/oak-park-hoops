// Resolutions page: order and filter the team cards.
// The cards are in the page's own HTML. This script only moves and hides them,
// so the page reads the same without it.
(function () {
  "use strict";
  var grid = document.querySelector("[data-res-grid]");
  var tools = document.querySelector("[data-res-tools]");
  var status = document.querySelector("[data-res-status]");
  if (!grid || !tools) return;

  var cards = Array.prototype.slice.call(grid.children);
  var order = "gap";
  var show = "";
  var buttons = [];

  function words(card, selector) { return card.querySelector(selector).textContent; }

  // One filter per resolution, the most common first. Ties keep the order of the cards.
  var counts = {};
  var resolutions = [];
  cards.forEach(function (card) {
    var stat = card.getAttribute("data-stat");
    if (!(stat in counts)) {
      counts[stat] = 0;
      resolutions.push({ stat: stat, title: words(card, ".res-title"), first: resolutions.length });
    }
    counts[stat] += 1;
  });
  resolutions.sort(function (a, b) { return counts[b.stat] - counts[a.stat] || a.first - b.first; });

  function group(label) {
    var box = document.createElement("div");
    box.className = "filters";
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", label);
    var name = document.createElement("span");
    name.className = "res-label";
    name.textContent = label;
    box.appendChild(name);
    tools.appendChild(box);
    return box;
  }

  function button(box, label, isPressed, onPress) {
    var node = document.createElement("button");
    node.type = "button";
    node.textContent = label;
    node.addEventListener("click", function () { onPress(); draw(); });
    box.appendChild(node);
    buttons.push({ node: node, isPressed: isPressed });
  }

  function draw() {
    cards
      .slice()
      .sort(function (a, b) {
        if (order === "team") return words(a, ".res-team").localeCompare(words(b, ".res-team"));
        return a.getAttribute("data-gap") - b.getAttribute("data-gap");
      })
      .forEach(function (card) {
        card.hidden = show !== "" && card.getAttribute("data-stat") !== show;
        grid.appendChild(card);
      });
    buttons.forEach(function (item) { item.node.setAttribute("aria-pressed", item.isPressed() ? "true" : "false"); });
    if (status) {
      var how = order === "team" ? "in A to Z order" : "biggest gap first";
      var chosen = resolutions.filter(function (r) { return r.stat === show; })[0];
      status.textContent = chosen
        ? chosen.title + ": " + counts[show] + (counts[show] === 1 ? " team, " : " teams, ") + how + "."
        : "All " + cards.length + " teams, " + how + ".";
    }
  }

  var orderBox = group("Order");
  button(orderBox, "Biggest gap first", function () { return order === "gap"; }, function () { order = "gap"; });
  button(orderBox, "Team A to Z", function () { return order === "team"; }, function () { order = "team"; });

  var showBox = group("Show");
  button(showBox, "All " + cards.length, function () { return show === ""; }, function () { show = ""; });
  resolutions.forEach(function (r) {
    button(showBox, r.title + " (" + counts[r.stat] + ")", function () { return show === r.stat; }, function () { show = r.stat; });
  });

  tools.hidden = false;
  draw();
})();
