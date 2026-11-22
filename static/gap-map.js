import cytoscape from "./vendor/cytoscape/cytoscape-3.35.0.js";

// The catalog supplies every branch; only the signed-in learner's cards supply stars.
export function createGapMap(canvas, catalog, colors, openCard) {
  const root = { id: "root", label: "GAP", children: [], color: "#859499" };
  const expanded = new Set([root.id]);
  let previousCards, previousIgnored, matching, focused = null;
  const cy = cytoscape({
    container: canvas, elements: [], layout: { name: "preset" }, minZoom: 0.14, maxZoom: 4,
    autoungrabify: true, boxSelectionEnabled: false, autounselectify: true,
    style: [
      { selector: "node", style: {
        label: "data(label)", "background-color": "data(color)", width: "data(size)", height: "data(size)",
        "font-size": 13, "font-family": "system-ui, sans-serif", color: "#a5a5a5",
        "text-valign": "bottom", "text-margin-y": 5, "text-events": "yes", "overlay-opacity": 0,
      } },
      { selector: "node.root, node.category", style: { "font-size": 16, "font-weight": 600 } },
      { selector: "node.card", style: { "text-max-width": 104, "text-wrap": "ellipsis", "font-size": 12 } },
      { selector: "edge", style: { width: 1.2, "line-color": "data(color)", opacity: .42, "curve-style": "straight" } },
      { selector: ".dim", style: { opacity: .23 } },
      { selector: "node.focused", style: { "border-width": 2.5, "border-color": "data(color)", "border-opacity": .55, "border-style": "double" } },
    ],
  });
  const theme = () => cy.style().selector("node").style("color", getComputedStyle(canvas).color).update();
  theme();
  const observer = new MutationObserver(theme);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  const systemTheme = matchMedia("(prefers-color-scheme: light)");
  systemTheme.addEventListener("change", theme);

  function build(cards) {
    const paths = new Map();
    const byCategory = new Map();
    function branch(source, path, color) {
      const id = JSON.stringify(path);
      const node = { id, label: source.name, color, children: [], leaf: !source.children };
      paths.set(id, node);
      node.children = (source.children || []).map(child => branch(child, [...path, child.name], color));
      return node;
    }
    root.children = catalog.categories.map(category => {
      const node = branch(category, [category.name], colors[category.name]);
      byCategory.set(category.name, node);
      return node;
    });
    const unplaced = new Map();
    for (const gap of cards) {
      const category = gapCategory(gap);
      const path = [category, ...gapLeaf(gap).split(" / ")];
      let parent = paths.get(JSON.stringify(path));
      if (!parent?.leaf) {
        const group = byCategory.get(category) || root;
        parent = unplaced.get(group);
        if (!parent) {
          parent = { id: "unplaced:" + group.id, label: "待归类", color: group.color, children: [] };
          group.children.push(parent);
          unplaced.set(group, parent);
        }
      }
      parent.children.push({ id: "gap:" + gap.id, gap, color: parent.color, children: [],
        label: plainLine(gap.card?.title || gap.recall_question || unitLabel(gap.unit)) });
    }
  }

  // Allocate an angular sector to each visible subtree. Filtering never runs this layout.
  function draw(anchor) {
    const at = anchor && cy.getElementById(anchor).renderedPosition();
    const weights = new Map();
    function measure(n) {
      let weight = 1;
      if (expanded.has(n.id) && n.children.length) weight = n.children.reduce((sum, child) => sum + measure(child), 0);
      weights.set(n, weight);
      return weight;
    }
    const total = measure(root);
    const elements = [];
    function place(n, parent, depth, start, span) {
      const angle = start + span / 2;
      const radius = depth * Math.max(105, total * 9);
      const kind = n.gap ? "card" : depth === 0 ? "root" : depth === 1 ? "category" : "branch";
      elements.push({ group: "nodes", data: { id: n.id, label: n.label, color: n.color,
        size: { root: 22, category: 17, branch: 12, card: 9 }[kind] }, scratch: { entry: n },
        position: { x: radius * Math.cos(angle), y: radius * Math.sin(angle) }, classes: kind });
      if (parent) elements.push({ group: "edges", data: { id: "edge:" + n.id, source: parent.id, target: n.id, color: n.color } });
      if (!expanded.has(n.id)) return;
      for (const child of n.children) {
        const arc = span * weights.get(child) / weights.get(n);
        place(child, n, depth + 1, start, arc);
        start += arc;
      }
    }
    place(root, null, 0, -Math.PI / 2, Math.PI * 2);
    cy.batch(() => { cy.elements().remove(); cy.add(elements); highlight(); });
    if (at && cy.getElementById(anchor).length) {
      const now = cy.getElementById(anchor).renderedPosition();
      cy.panBy({ x: at.x - now.x, y: at.y - now.y });
      if (expanded.has(anchor)) {
        const branch = cy.getElementById(anchor);
        const nearby = branch.union(branch.outgoers("node"));
        const bounds = nearby.renderedBoundingBox();
        if (bounds.x1 < 8 || bounds.y1 < 8 || bounds.x2 > cy.width() - 8 || bounds.y2 > cy.height() - 8) {
          cy.fit(nearby, 28);
        }
      }
    } else cy.fit(cy.elements(), 36);
  }
  function highlight() {
    function visit(n) {
      let match = !!n.gap && matching.has(n.gap.id);
      for (const child of n.children) if (visit(child)) match = true;
      cy.getElementById(n.id).toggleClass("dim", !match).toggleClass("focused", n.id === focused);
      cy.getElementById("edge:" + n.id).toggleClass("dim", !match);
      return match;
    }
    visit(root);
  }
  cy.on("tap", "node", e => {
    const n = e.target.scratch("entry");
    focused = n.id;
    if (n.gap) { cy.batch(highlight); openCard(n.gap); return; }
    if (n === root) { expanded.clear(); expanded.add(root.id); draw(); return; }
    if (!n.children.length) { cy.batch(highlight); return; }
    if (expanded.has(n.id)) expanded.delete(n.id);
    else expanded.add(n.id);
    draw(n.id);
  });
  return {
    update(all, visible, ignored) {
      matching = new Set(visible.map(g => g.id));
      if (previousCards !== all || previousIgnored !== ignored) {
        build(all.filter(g => !!g.unit.ignored === ignored));
        previousCards = all;
        previousIgnored = ignored;
        draw();
      } else cy.batch(highlight);
    },
    destroy() {
      observer.disconnect();
      systemTheme.removeEventListener("change", theme);
      cy.destroy();
    },
  };
}
