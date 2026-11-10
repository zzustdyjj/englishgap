// Same-origin mutation marker: cross-site forms cannot impersonate App requests.
(() => {
  const original = window.fetch.bind(window);
  let account = null;
  try { if (parent !== window) account = parent.saturnAccountId || null; } catch {}
  const navigate = path => (parent !== window ? parent : window).location.replace(path);
  window.fetch = (input, options = {}) => {
    const url = new URL(input instanceof Request ? input.url : input, location.href);
    const method = (options.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
    if (url.origin === location.origin) {
      const headers = new Headers(options.headers || (input instanceof Request ? input.headers : undefined));
      if (!['GET','HEAD','OPTIONS'].includes(method)) headers.set('X-Saturn-Request', '1');
      if (account) headers.set('X-Saturn-Account', account);
      options = {...options, headers};
    }
    return original(input, options).then(response => {
      const identity = url.origin === location.origin ? response.headers.get('X-Saturn-Account') : null;
      if (identity && account && identity !== account) {
        navigate('/');
        throw new Error('账户已切换，正在刷新');
      }
      if (identity) { account = identity; window.saturnAccountId = identity; }
      if (url.origin === location.origin && response.status === 401) {
        navigate('/login');
        throw new Error('请重新登录');
      }
      return response;
    });
  };
  // A back-navigation must not restore a signed-out user's learning page from bfcache.
  window.addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
  window.addEventListener('storage', event => { if (event.key === 'accountChanged') navigate('/'); });
})();
