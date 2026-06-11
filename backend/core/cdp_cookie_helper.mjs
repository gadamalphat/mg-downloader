const action = process.argv[2];
const port = Number(process.argv[3] || 9333);
const inputUrl = process.argv[4] || "https://www.mgtv.com";

if (!action || Number.isNaN(port)) {
  console.error("Usage: node cdp_cookie_helper.mjs <cookies|open> <port> [url]");
  process.exit(2);
}

async function getJson(url) {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`HTTP ${response.status} for ${url}`);
  }
  return response.json();
}

function withTimeout(ms, promise) {
  return Promise.race([
    promise,
    new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), ms)),
  ]);
}

async function connectBrowserWebSocket() {
  const version = await withTimeout(3000, getJson(`http://127.0.0.1:${port}/json/version`));
  const wsUrl = version.webSocketDebuggerUrl;
  if (!wsUrl) {
    throw new Error("No webSocketDebuggerUrl from browser.");
  }

  const ws = new WebSocket(wsUrl);
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("WebSocket open timeout")), 4000);
    ws.onopen = () => {
      clearTimeout(timer);
      resolve();
    };
    ws.onerror = () => {
      clearTimeout(timer);
      reject(new Error("WebSocket open failed"));
    };
  });
  return ws;
}

function createRpc(ws) {
  let id = 0;
  const pending = new Map();

  ws.onmessage = (event) => {
    let data;
    try {
      data = JSON.parse(event.data);
    } catch {
      return;
    }
    if (data.id && pending.has(data.id)) {
      const { resolve, reject } = pending.get(data.id);
      pending.delete(data.id);
      if (data.error) reject(new Error(data.error.message || "CDP error"));
      else resolve(data.result || {});
    }
  };

  function send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const mid = ++id;
      pending.set(mid, { resolve, reject });
      ws.send(JSON.stringify({ id: mid, method, params }));
    });
  }

  return { send };
}

async function closeWebSocket(ws) {
  try {
    ws.close();
  } catch {}
}

async function runCookies() {
  const ws = await connectBrowserWebSocket();
  const rpc = createRpc(ws);
  const result = await withTimeout(5000, rpc.send("Storage.getCookies"));
  await closeWebSocket(ws);
  process.stdout.write(JSON.stringify({ cookies: result.cookies || [] }));
}

async function runOpen() {
  const tabs = await withTimeout(3000, getJson(`http://127.0.0.1:${port}/json/list`));
  const hit = (tabs || []).find((tab) => {
    const url = String(tab.url || "");
    return url.startsWith("https://www.mgtv.com");
  });
  if (hit) {
    process.stdout.write(JSON.stringify({ ok: true, reused: true, tabId: hit.id }));
    return;
  }

  const endpoint = `http://127.0.0.1:${port}/json/new?${encodeURIComponent(inputUrl)}`;
  let target;
  try {
    const putResp = await withTimeout(
      3000,
      fetch(endpoint, { method: "PUT" })
    );
    if (!putResp.ok) throw new Error(`HTTP ${putResp.status}`);
    target = await putResp.json();
  } catch {
    target = await withTimeout(3000, getJson(endpoint));
  }
  process.stdout.write(JSON.stringify({ ok: true, reused: false, tabId: target.id }));
}

async function main() {
  if (action === "cookies") {
    await runCookies();
    return;
  }
  if (action === "open") {
    await runOpen();
    return;
  }
  throw new Error(`Unsupported action: ${action}`);
}

main().catch((error) => {
  console.error(error?.message || String(error));
  process.exit(1);
});
