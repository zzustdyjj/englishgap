// 按一次物理输入识别点按：动画不锁输入，也不靠一段时间吞掉所有 click。
// 键盘 / 辅助技术继续走原生 click；输入框、媒体等原生控件保持默认行为。
(() => {
  let press = null, pending = null;
  const deferred = new Map();
  function flush() { const jobs=[...deferred.values()];deferred.clear();for (const render of jobs) render(); }
  const selector = 'button, a[href], summary, [role="button"], li[data-tap], .vs-thumb, .msg > img, #lightbox > img, #drawer-backdrop, .sheet-scrim, #lightbox';
  function controlFor(target) {
    if (!(target instanceof Element) || target.closest('input, textarea, select, audio, video, [contenteditable="true"]')) return null;
    const control = target.closest(selector);
    return control && !control.matches(':disabled, [aria-disabled="true"]') && !control.closest('[inert]') ? control : null;
  }
  document.addEventListener('pointerdown', e => {
    // 新手势立刻接管；上一次滑动产生的补发 click 不能屏蔽它。
    pending = null;
    if (!e.isPrimary || e.button !== 0) { if (press) press.moved = true; return; }
    if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) { press=null;flush();return; }
    press = { target:e.target, id:e.pointerId, control:controlFor(e.target), x:e.clientX, y:e.clientY, moved:false };
  }, true);
  document.addEventListener('pointermove', e => {
    if (press?.id === e.pointerId && Math.hypot(e.clientX-press.x,e.clientY-press.y) >= 10) press.moved = true;
  }, true);
  function finish(e, cancelled) {
    if (press?.id !== e.pointerId) return;
    const p = press; press = null;
    if (Math.hypot(e.clientX-p.x,e.clientY-p.y) >= 10) p.moved = true;
    pending = {id:e.pointerId,x:e.clientX,y:e.clientY,at:performance.now(),control:p.control};
    // 只接管明确的按钮点按。空白处保留原生 click，拖动或取消则屏蔽该手势的尾随 click。
    if (!p.control && !p.moved && !cancelled) pending = null;
    if (!cancelled && !p.moved && p.control?.isConnected && !p.control.matches(':disabled, [aria-disabled="true"]')) p.control.click();
    flush();
  }
  document.addEventListener('pointerup',e=>finish(e,false),true);
  document.addEventListener('pointercancel',e=>finish(e,true),true);
  // Android may synthesize a mouse press on a newly revealed text field after the
  // original button already navigated at pointerup. A fresh physical tap clears pending.
  document.addEventListener('mousedown',e=>{
    if (pending?.control && e.sourceCapabilities?.firesTouchEvents &&
        e.target.matches('input,textarea,select,[contenteditable=true]') &&
        Math.hypot(e.clientX-pending.x,e.clientY-pending.y)<12) e.preventDefault();
  },true);
  document.addEventListener('click',e=>{
    if (!pending || !e.isTrusted || e.detail === 0) return;
    const same = e.pointerId > 0 ? e.pointerId === pending.id : Math.hypot(e.clientX-pending.x,e.clientY-pending.y)<12;
    if (same && performance.now()-pending.at<700) { pending=null;e.preventDefault();e.stopImmediatePropagation(); }
  },true);
  window.addEventListener('blur',()=>{press=null;flush();});
  window.TapControl = {
    claim: id => { if (press && (id == null || press.id === id)) press.moved=true; },
    // 手指按住历史条目时，保留命中的节点到抬手；只延后那次列表重绘，不延后操作本身。
    deferRender: (root, render) => {
      if (press && root.contains(press.target)) { deferred.set(root,render);return true; }
      return false;
    }
  };
})();
