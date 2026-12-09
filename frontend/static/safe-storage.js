/* 魔搭创空间把本应用放在 iframe 里。浏览器拦截第三方存储时（Safari、Chrome 无痕或关闭第三方 Cookie），
   单是读取 localStorage 就会报 SecurityError，后面的脚本一启动就中断：快排/精排和编辑精选都不显示。
   这里先探测一次；不能用就换成只在本页有效的内存存储，页面照常工作，刷新后恢复默认。
   必须排在所有业务脚本之前加载。 */
(() => {
  const memory = () => {
    const data = new Map();
    return {
      get length() { return data.size; },
      key: i => [...data.keys()][i] ?? null,
      getItem: k => (data.has(String(k)) ? data.get(String(k)) : null),
      setItem: (k, v) => { data.set(String(k), String(v)); },
      removeItem: k => { data.delete(String(k)); },
      clear: () => data.clear(),
    };
  };
  for (const name of ["localStorage", "sessionStorage"]) {
    try {
      const store = window[name];
      store.setItem("__tg_probe__", "1");
      store.removeItem("__tg_probe__");
      continue;  // 能正常读写，不动它
    } catch { /* 被浏览器拦截，下面换内存存储 */ }
    try { Object.defineProperty(window, name, { value: memory(), configurable: true }); }
    catch { /* 连替换都不允许时，业务脚本自己的 try/catch 仍会兜底 */ }
  }
})();
