/* Menus stay beside the selected message; no transforms on the message itself. */
(() => {
  let overlay = null;
  function close() {
    if (!overlay) return false;
    overlay.remove(); overlay = null;
    return true;
  }
  function open(target, actions, {point} = {}) {
    close();
    const selected = window.getSelection();
    if (selected?.rangeCount && selected.getRangeAt(0).intersectsNode(target)) selected.removeAllRanges();
    overlay = document.createElement('div');
    overlay.className = 'message-menu-layer';
    const menu = document.createElement('div');
    menu.className = 'message-menu';
    menu.setAttribute('aria-label', '消息操作');
    for (const action of actions) {
      const button = document.createElement('button');
      button.type = 'button'; button.textContent = action.label;
      if (action.hint) button.title = action.hint;
      if (action.danger) button.className = 'danger';
      button.disabled = !!action.disabled;
      button.onclick = () => { close(); action.run(); };
      menu.append(button);
    }
    overlay.append(menu);
    overlay.addEventListener('pointerdown', e => { if (e.target === overlay) { e.preventDefault(); close(); } });
    document.body.append(overlay);
    const view = window.visualViewport;
    const left = (view?.offsetLeft || 0) + 8, top = (view?.offsetTop || 0) + 8;
    const right = left + (view?.width || innerWidth) - 16;
    const bottom = top + (view?.height || innerHeight) - 16;
    menu.style.maxWidth = `${right-left}px`;
    menu.style.maxHeight = `${bottom-top}px`;
    const r = target.getBoundingClientRect(), size = menu.getBoundingClientRect();
    const focusY=point ? Math.max(top,Math.min(point.y,bottom)) : null;
    const y = focusY!==null ? (focusY-size.height-14>=top ? focusY-size.height-14 : focusY+14)
      : r.top-size.height-8 >= top ? r.top-size.height-8 : r.bottom+8;
    menu.style.left = `${Math.max(left, Math.min(r.left, right-size.width))}px`;
    menu.style.top = `${Math.max(top, Math.min(y, bottom-size.height))}px`;
    menu.querySelector('button:not(:disabled)')?.focus({preventScroll:true});
  }
  addEventListener('keydown', e => { if (e.key === 'Escape' && close()) e.stopImmediatePropagation(); }, true);
  addEventListener('resize', close);
  window.visualViewport?.addEventListener('resize', close);
  document.addEventListener('scroll', e => { if (!overlay?.contains(e.target)) close(); }, true);
  window.MessageActions = {open, close};
})();
