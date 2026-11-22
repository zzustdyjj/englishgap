const golden = Math.PI * (3 - Math.sqrt(5));
const separation = 20;

export function layoutGraph(nodes, previous = {}) {
  const positions = {}, children = new Map(), cards = [];
  for (const node of nodes) {
    if (node.kind === "gap") { cards.push(node); continue; }
    if (!children.has(node.parent)) children.set(node.parent, []);
    children.get(node.parent).push(node);
  }
  function place(parent, start, arc) {
    const group = children.get(parent) || [];
    const minimum = parent === "root" ? Math.min(Math.PI / 6, arc / group.length) : 0;
    const weights = group.map(n => Math.sqrt(1 + n.count));
    const total = weights.reduce((sum, w) => sum + w, 0);
    const free = arc - minimum * group.length;
    group.forEach((n, i) => {
      const span = minimum + free * weights[i] / total;
      const angle = start + span / 2;
      const radius = n.kind === "leaf" ? Math.max(1350, 1600 + (n.depth - 5) * 300)
        : 300 + (n.depth - 1) * 350;
      positions[n.id] = previous[n.id] || { x: radius * Math.cos(angle), y: radius * Math.sin(angle) };
      place(n.id, start, span);
      start += span;
    });
  }
  positions.root = {x: 0, y: 0};
  place("root", -Math.PI / 2, Math.PI * 2);
  const grid = new Map(), cursors = new Map(), episodes = new Map();
  function remember(id, pt) {
    positions[id] = pt;
    const cell = [Math.floor(pt.x / separation), Math.floor(pt.y / separation)].join(",");
    if (!grid.has(cell)) grid.set(cell, []);
    grid.get(cell).push(pt);
  }
  function vacant(x, y) {
    const col = Math.floor(x / separation), row = Math.floor(y / separation);
    for (let i = col-1; i <= col+1; i++) for (let j = row-1; j <= row+1; j++) {
      if (grid.get([i,j].join(","))?.some(p => (p.x-x)**2 + (p.y-y)**2 < separation**2)) return false;
    }
    return true;
  }
  for (const n of cards) {
    const saved = previous[n.id];
    if (saved?.leaf === n.leaf) {
      remember(n.id, saved);
      if (n.episode) episodes.set(n.leaf + ":" + n.episode, saved);
    }
  }
  for (const n of cards) {
    if (positions[n.id]) continue;
    const leaf = positions[n.leaf], group = n.leaf + ":" + n.episode;
    const nearby = n.episode && episodes.get(group);
    const angle = Math.atan2(leaf.y, leaf.x);
    const cx = nearby ? nearby.x : leaf.x + 68 * Math.cos(angle);
    const cy = nearby ? nearby.y : leaf.y + 68 * Math.sin(angle);
    let i = nearby ? 0 : cursors.get(n.leaf) || 0;
    for (;;) {
      const radius = (nearby ? 23 : 60) + 14 * Math.sqrt(i);
      const x = cx + radius * Math.cos(angle + i * golden), y = cy + radius * Math.sin(angle + i * golden);
      i++;
      if (!vacant(x,y)) continue;
      remember(n.id, {x, y, leaf: n.leaf});
      if (n.episode && !nearby) episodes.set(group, positions[n.id]);
      if (!nearby) cursors.set(n.leaf,i);
      break;
    }
  }
  return positions;
}
if (typeof WorkerGlobalScope !== "undefined" && self instanceof WorkerGlobalScope) {
  self.onmessage = ({data}) => self.postMessage(layoutGraph(data.nodes, data.previous));
}
