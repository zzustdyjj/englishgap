(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  window.addEventListener('pageshow', event => { if (event.persisted) location.replace('/login'); });
  const activation = new URLSearchParams(location.hash.slice(1)).get('activate') || '';
  if (activation) history.replaceState(null, '', '/login');
  let mode = activation ? 'activate' : 'login', busy = false, recoveryCode = '', registeredName = '';
  const titles = {login:'登录，继续你的学习', register:'创建自己的学习空间', recover:'使用恢复码重置密码', activate:'激活 first001，保留你的全部学习记录'};
  const labels = {login:'登录',register:'创建账号',recover:'重置密码',activate:'设置密码并激活'};
  function show(next) {
    if (busy) return;
    mode = next;
    $('account-title').textContent = titles[mode];
    $('account-submit').textContent = labels[mode];
    $('confirm-field').classList.toggle('hidden', mode === 'login');
    $('confirm').required = mode !== 'login';
    $('recovery-field').classList.toggle('hidden', mode !== 'recover');
    $('recovery').required = mode === 'recover';
    $('register-hint').classList.toggle('hidden', !['register','activate'].includes(mode));
    $('reset-hint').classList.toggle('hidden', mode !== 'recover');
    $('password-label').textContent = mode === 'recover' ? '新密码' : '密码';
    $('password').autocomplete = mode === 'login' ? 'current-password' : 'new-password';
    $('password').minLength = mode === 'login' ? 1 : 8;
    $('username').readOnly = mode === 'activate';
    if (mode === 'activate') $('username').value = 'first001';
    $('password').value = $('confirm').value = $('recovery').value = '';
    $('account-error').classList.add('hidden');
    document.querySelectorAll('[data-mode]').forEach(button => button.classList.toggle('hidden', button.dataset.mode === mode || (mode !== 'login' && button.dataset.mode !== 'login')));
  }
  document.querySelectorAll('[data-mode]').forEach(button => button.onclick = () => show(button.dataset.mode));
  $('account-form').onsubmit = async event => {
    event.preventDefault();
    if (busy) return;
    $('account-error').classList.add('hidden');
    if (mode !== 'login' && $('password').value !== $('confirm').value) return error('两次输入的密码不一致');
    busy = true;
    $('account-submit').disabled = true;
    try {
      const response = await fetch('/api/account/' + mode, {
        method:'POST', headers:{'Content-Type':'application/json', 'X-Saturn-Request':'1'},
        body:JSON.stringify({username:$('username').value, password:$('password').value,
          confirm:$('confirm').value, recovery_code:$('recovery').value, activation})
      });
      const data = await response.json();
      if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : '请检查账号和密码格式');
      try { localStorage.setItem('accountChanged', String(Date.now()) + Math.random()); } catch {}
      $('password').value = $('confirm').value = $('recovery').value = '';
      if (!data.recovery_code) { location.replace('/'); return; }
      recoveryCode = data.recovery_code;
      registeredName = data.username;
      $('account-form').classList.add('hidden');
      $('account-links').classList.add('hidden');
      $('recovery-result').classList.remove('hidden');
      $('account-title').textContent = mode === 'recover' ? '密码已重置，请保存新的恢复码' : '请先保存恢复码';
      $('recovery-value').textContent = recoveryCode;
      $('saved').textContent = mode === 'recover' ? '我已保存，重新登录' : '我已保存，进入 App';
    } catch (e) { error(e instanceof TypeError ? '网络连接失败，请稍后重试' : e.message); }
    finally { busy = false; $('account-submit').disabled = false; }
  };
  function error(message) { $('account-error').textContent = message; $('account-error').classList.remove('hidden'); }
  $('copy-code').onclick = async () => {
    try { await navigator.clipboard.writeText(recoveryCode); $('copy-code').textContent = '已复制'; }
    catch { $('copy-code').textContent = '请长按上方恢复码复制'; }
  };
  $('download-code').onclick = () => {
    const url = URL.createObjectURL(new Blob([`Saturn English\n账号：${registeredName}\n恢复码：${recoveryCode}\n请妥善保管，不要分享。`], {type:'text/plain;charset=utf-8'}));
    const link = document.createElement('a'); link.href = url; link.download = `SaturnEnglish-${registeredName}-恢复码.txt`; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  $('saved').onclick = () => location.replace(mode === 'recover' ? '/login' : '/');
  show(mode);
})();
