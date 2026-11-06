// 网络协议层：不依赖页面 DOM，也不负责账户身份（由 account-transport.js 处理）。
(() => {
  function errorText(detail, status) {
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map(x => x.msg || "输入格式不正确").join("；");
    return `请求失败（${status}）`;
  }

  async function request(path, options = {}) {
    const res = await fetch(path, options);
    if (res.status === 401) {
      location.href = "/login";
      throw new Error("请先登录");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(errorText(data.detail, res.status));
    return data;
  }

  async function readEvents(res, onEvent) {
    if (!res.body) throw new Error("没有收到响应内容，请重试");
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "", data = [], complete = false;
    async function line(text) {
      if (!text) {
        if (data.length) {
          const payload = data.join("\n");
          data = [];
          await onEvent(JSON.parse(payload));
        }
      } else if (text === "data" || text.startsWith("data:")) {
        data.push(text.slice(text === "data" ? 4 : 5).replace(/^ /, ""));
      }
    }
    try {
      for (;;) {
        const {value, done} = await reader.read();
        buffer += done ? decoder.decode() : decoder.decode(value, {stream:true});
        let consumed = 0;
        const endings = /\r\n|\r|\n/g;
        for (let match; (match = endings.exec(buffer));) {
          // CRLF 可能恰好跨网络块；保留尾部 CR 等下一块再判断。
          if (!done && match[0] === "\r" && endings.lastIndex === buffer.length) break;
          await line(buffer.slice(consumed, match.index));
          consumed = endings.lastIndex;
        }
        buffer = buffer.slice(consumed);
        if (done) { complete = true; break; }
      }
      // SSE 未用空行结束的帧不派发；是否收到 done 由各业务判断。
    } finally {
      if (!complete) await reader.cancel().catch(() => {});
      reader.releaseLock();
    }
  }

  window.SaturnTransport = {request, readEvents};
})();
