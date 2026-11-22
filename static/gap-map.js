import cytoscape from "./vendor/cytoscape/cytoscape-3.35.0.js";

const palette = {
  dark: ["#f6c77a","#f0955a","#e7839b","#c68ada","#8fa5f3","#57cbbb"],
  light: ["#997021","#a95529","#ac415f","#8648a0","#4d68af","#257d74"],
};
const categories = ["单词","表达","语法","语音","语篇","语用"];

function graphStyle(canvas, heavy, zoom, cy) {
  const css = getComputedStyle(canvas);
  const fg = css.getPropertyValue("--iris-fg").trim(), bg = css.getPropertyValue("--iris-bg").trim();
  const light = getComputedStyle(document.documentElement).colorScheme === "light";
  const colors = palette[light ? "light" : "dark"];
  const font = (size) => size / zoom;
  const style = (selector, style) => ({selector, style});
  // In the overview, labels sit outside the six spokes. Reserve a screen-space
  // row on each side so small categories remain readable at phone fit zoom.
  const offsets = new Map();
  if (cy && zoom < .25) {
    for (const sign of [-1,1]) {
      let bottom = -Infinity;
      const side = cy.nodes(".category").filter(n=>(n.position("x") < 0 ? -1 : 1) === sign)
        .sort((a,b)=>a.position("y")-b.position("y"));
      side.forEach(n=>{
        const y = n.position("y")*zoom, row = Math.max(y,bottom + 16);
        offsets.set(n.id(), (row-y)/zoom);
        bottom = row;
      });
    }
  }
  return [
    style("node", {width:"data(size)", height:"data(size)", "background-color":fg, label:"", color:fg,
      "font-family":"system-ui, sans-serif","font-size":font(12), "text-valign":"bottom","text-margin-y":font(3),
      "text-outline-width": heavy ? 0 : font(1.4), "text-outline-color":bg,"overlay-opacity":0, "text-events":"no"}),
    ...categories.map((name,i)=>style('[category = "'+name+'"]',{"background-color":colors[i],"line-color":colors[i],"border-color":colors[i]})),
    style("node.root, node.category",{label:"data(caption)","font-weight":650,"font-size":font(zoom<.25?11:15),
      "border-width":5,"border-opacity":.4,"text-events":"yes"}),
    style("node.root",{"border-color":fg,"border-width":4,"border-opacity":.25,
      "text-valign":"top","text-margin-y":-font(4),width:Math.max(56,font(7)),height:Math.max(56,font(7))}),
    ...(zoom < .25 ? [style("node.category",{
      width:Math.max(36,font(5)),height:Math.max(36,font(5)), "text-valign":"center",
      "text-halign":n=>n.position("x")<0?"left":"right",
      "text-margin-x":n=>(n.position("x")<0?-1:1)*font(4),
      "text-margin-y":n=>offsets.get(n.id())||0,
    })] : []),
    style("node.branch",{"background-opacity":.72,label:zoom>=.6?"data(label)":""}),
    style("node.branch[depth = 2]",{label:zoom>=.25?"data(label)":""}),
    style("node.leaf",{"background-opacity":.65,label:zoom>=.6?"data(label)":""}),
    style("node.empty",{"background-opacity":.12,"border-width":1,"border-style":"dashed","border-opacity":.6}),
    style("node.gap",{width:n=>Math.max(n.data("size"),font(1.9)),height:n=>Math.max(n.data("size"),font(1.9)),label:zoom>2.5?"data(detail)":zoom>1.2?"data(short)":"","font-size":font(12),
      "text-wrap":"wrap","text-max-width":font(220)}),
    style("node.error",{"border-color":css.getPropertyValue("--iris-c2").trim(),"border-width":2}),
    style("edge",{width:Math.max(1,font(.65)),"line-color":fg,opacity:light?.23:.18,"curve-style":"straight","events":"no"}),
    style("edge.attach",{width:Math.max(.8,font(.5)),opacity:.32}),
    ...categories.map((name,i)=>style('edge.attach[category = "'+name+'"], edge.same_episode[category = "'+name+'"]',{"line-color":colors[i]})),
    style("edge.same_episode",{width:1,opacity:.44,"line-style":"dashed"}),
    style(".off",{display:"none"}),style(".dim",{opacity:.15}),style("edge.dim",{opacity:.045}),
    style("node.selected",{"border-color":fg,"border-width":3,"border-opacity":.9}),
  ];
}

export function createGapMap(canvas, graph, options) {
  const area = canvas.parentElement, info = area.querySelector(".gm-info");
  const byId = new Map(graph.nodes.map(n=>[n.id,n]));
  const children = new Map(), episode = new Map();
  for (const n of graph.nodes) {
    if (!children.has(n.parent)) children.set(n.parent,[]);
    children.get(n.parent).push(n);
    if (n.episode) {
      if (!episode.has(n.episode)) episode.set(n.episode,[]);
      episode.get(n.episode).push(n);
    }
  }
  const key = options.account && "gap-map-layout:" + options.account + ":" + graph.tree_version;
  let previous = {};
  try { if (key) previous = JSON.parse(localStorage.getItem(key)) || {}; } catch {}
  const page = area.closest("#page-gaps");
  const sizePage = () => {page.style.height = `calc(100dvh - ${Math.max(0,page.getBoundingClientRect().top)}px)`;};
  sizePage();
  const heavy = graph.nodes.length>1500;
  const cy = cytoscape({container:canvas, elements:[],layout:{name:"preset"},minZoom:.08,maxZoom:4,
    textureOnViewport:true,hideEdgesOnViewport:heavy,pixelRatio:Math.min(devicePixelRatio,2),
    motionBlur:false,autoungrabify:true,autounselectify:true,boxSelectionEnabled:false,
    style:graphStyle(canvas,heavy,1)});
  const worker = new Worker(new URL("./gap-graph-layout.js", import.meta.url),{type:"module"});
  let disposed=false, ready=false, full=false, selected=null, filter={}, frame=0, zoomFrame=0, zoomKey="";
  const life = new AbortController(), on = {signal:life.signal};
  window.addEventListener("resize",sizePage,on);
  function subtree(n, into=new Set()) {
    into.add(n.id);
    for (const child of children.get(n.id)||[]) subtree(child,into);
    return into;
  }
  function parents(n, set) {
    while(n) { set.add(n.id); n=byId.get(n.parent); }
  }
  function branchIds() {
    if (!selected) return null;
    const set = new Set();
    if (selected.kind==="gap") {
      for (const peer of episode.get(selected.episode)||[]) set.add(peer.id);
      set.add(selected.id); set.add(selected.leaf);
    } else {subtree(selected,set); parents(selected,set);}
    return set;
  }
  function marks() {
    if (!ready) return;
    const active=branchIds(), filtered=filter.day || filter.query || filter.category;
    cy.batch(()=>{
      cy.nodes().forEach(el=>{
        const n=byId.get(el.id()), gap=n.kind==="gap";
        el.toggleClass("off",!full && !gap && !n.count && n.depth>1);
        const dim=active ? !active.has(n.id) : gap ? filtered && !filter.ids.has(n.gap_id)
          : filter.category && n.category && n.category!==filter.category;
        el.toggleClass("dim",!!dim).toggleClass("selected",n.id===selected?.id);
      });
      cy.edges().forEach(e=>e.toggleClass("dim",e.source().hasClass("dim") || e.target().hasClass("dim")));
    });
  }
  function fit(els,padding=40) {
    if (!els.length) return;
    cy.fit(els,padding);
    if (els.length===1) {cy.zoom(2);cy.center(els);}
  }
  function visible() {return cy.nodes().not(".off");}
  function fitMatches() {
    const matches=visible().filter(n=>n.hasClass("gap") && filter.ids?.has(n.data("gap_id")));
    fit(matches.length ? matches : visible());
  }
  function clear() {selected=null;info.hidden=true;marks();}
  function pick(n) {
    selected=n; marks();
    if(n.kind==="gap") {info.hidden=true;options.openCard(n);return;}
    if(n.kind==="root") {clear();fit(visible());return;}
    const set=subtree(n);
    fit(visible().filter(el=>set.has(el.id())));
    info.querySelector("strong").textContent=n.id.split("/").join(" · ")+" · "+n.count+" 张";
    info.querySelector("small").textContent=n.example || "";
    info.hidden=false;
  }
  info.querySelector("button").addEventListener("click",()=>{
    if(selected) options.showList(selected,Array.from(subtree(selected)).filter(id=>id.startsWith("gap:")).map(id=>byId.get(id).gap_id));
  },on);
  function zoomBy(factor,at={x:cy.width()/2,y:cy.height()/2}) {
    cy.zoom({level:Math.max(.08,Math.min(4,cy.zoom()*factor)),renderedPosition:at});
  }
  area.querySelector('[data-map-action="fit"]').addEventListener("click",()=>{clear();fit(visible());},on);
  area.querySelector('[data-map-action="plus"]').addEventListener("click",()=>zoomBy(1.6),on);
  area.querySelector('[data-map-action="minus"]').addEventListener("click",()=>zoomBy(1/1.6),on);
  cy.on("tap",e=>{if(e.target===cy)clear();else if(e.target.isNode())pick(byId.get(e.target.id()));});
  cy.on("dbltap",e=>{if(e.target===cy)zoomBy(2,e.renderedPosition);});
  function restyle(force=false) {
    const z=cy.zoom(), tier=[.25,.6,1.2,2.5].filter(t=>z>=t).length;
    const bucket=tier+":"+Math.round(Math.log(z)*12);
    if(force||bucket!==zoomKey){zoomKey=bucket; cy.style(graphStyle(canvas,heavy,z,cy));}
  }
  // Let the cached canvas track fingers continuously. Recompute label sizes after the gesture settles.
  cy.on("zoom",()=>{clearTimeout(zoomFrame);zoomFrame=setTimeout(()=>restyle(),100);});
  const watch=new MutationObserver(()=>restyle(true));
  watch.observe(document.documentElement,{attributes:true,attributeFilter:["data-theme"]});
  matchMedia("(prefers-color-scheme: light)").addEventListener("change",()=>restyle(true),on);
  worker.onmessage=({data:positions})=>{
    if(disposed)return;
    worker.terminate();
    try {if(key)localStorage.setItem(key,JSON.stringify(positions));}catch{}
    const measure = document.createElement("canvas").getContext("2d");
    measure.font = "12px system-ui, sans-serif";
    function questionLabel(text) {
      const lines = [""];
      for (const ch of text.replace(/\s+/g," ").trim()) {
        const line = lines.length - 1;
        if (measure.measureText(lines[line] + ch).width > 195) {
          if (line === 1) return lines.join("\n") + "…";
          lines.push(ch.trimStart());
        } else lines[line] += ch;
      }
      return lines.join("\n");
    }
    function element(n) {
      const size=n.kind==="gap"?6+2*Math.min(n.encounters,5)-(n.role==="side"?2:0)
        : {root:56,category:36,branch:n.depth===2?18:12,leaf:8}[n.kind];
      const data={...n,size,caption:n.kind==="category"?n.label+" "+n.count:n.label,
        detail:n.kind==="gap" ? questionLabel(n.label) : ""};
      return {data,position:positions[n.id],classes:[n.kind,n.role||"",n.kind==="leaf"&&!n.count?"empty":""].join(" ")};
    }
    const elements=graph.nodes.map(element);
    // Cytoscape reserves data.parent for compound containers; hierarchy uses explicit edges.
    for(const el of elements)delete el.data.parent;
    const edges=graph.edges.map((e,i)=>({data:{...e,id:"edge:"+i,category:byId.get(e.target).category},classes:e.kind}));
    const skeleton=elements.filter(n=>n.data.kind!=="gap");
    const cards=elements.filter(n=>n.data.kind==="gap");
    cy.add([...skeleton,...edges.filter(e=>e.data.kind==="tree")]);
    cy.nodes().filter(n=>!n.data("count") && n.data("depth")>1).addClass("off");
    fit(visible());
    const cardEdges=edges.filter(e=>e.data.kind!=="tree");
    function batch(i) {
      if(disposed)return;
      cy.add(cards.slice(i,i+200));
      if(i+200<cards.length){frame=requestAnimationFrame(()=>batch(i+200));return;}
      cy.add(cardEdges);ready=true;marks();
      if(filter.day||filter.query||filter.category)fitMatches();else fit(visible());
      restyle(true); options.loaded();
    }
    frame=requestAnimationFrame(()=>batch(0));
  };
  worker.onerror=()=>{if(!disposed)options.failed();};
  worker.postMessage({nodes:graph.nodes,previous});
  return {
    update(ids,category,day,query) {
      const move=category!==filter.category || query!==filter.query;
      filter={ids:new Set(ids),category,day,query};
      clear();if(ready&&move&&(category||query))fitMatches();
    },
    setFull(value) {full=value;clear();if(ready)fit(visible());},
    destroy(){disposed=true;worker.terminate();life.abort();page.style.height="";watch.disconnect();cancelAnimationFrame(frame);clearTimeout(zoomFrame);cy.destroy();info.hidden=true;},
  };
}
