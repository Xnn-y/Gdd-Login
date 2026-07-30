/**
 * options.js - 设置页面逻辑
 * 保存服务器地址和 API Key，保存后立即触发凭证拉取
 */

const DEFAULTS = {
  serverUrl: "http://localhost:8900",
  apiKey: "",
};

document.addEventListener("DOMContentLoaded", () => {
  const serverUrlInput = document.getElementById("serverUrl");
  const apiKeyInput = document.getElementById("apiKey");
  const saveBtn = document.getElementById("saveBtn");
  const status = document.getElementById("status");

  // 加载已保存的配置
  chrome.storage.local.get(["serverUrl", "apiKey"], (data) => {
    serverUrlInput.value = data.serverUrl || DEFAULTS.serverUrl;
    apiKeyInput.value = data.apiKey || DEFAULTS.apiKey;
  });

  // 保存
  saveBtn.addEventListener("click", async () => {
    const serverUrl = serverUrlInput.value.trim().replace(/\/+$/, "");
    const apiKey = apiKeyInput.value.trim();

    let parsed;
    try {
      parsed = validateServerUrl(serverUrl);
    } catch (err) {
      status.textContent = err.message;
      status.style.color = "#ff4d4f";
      return;
    }

    if (!apiKey) {
      status.textContent = "请输入 API Key";
      status.style.color = "#ff4d4f";
      return;
    }

    const originPattern = `${parsed.protocol}//${parsed.hostname}/*`;
    const granted = await chrome.permissions.request({
      origins: [originPattern],
    });
    if (!granted) {
      status.textContent = "未授予服务器访问权限";
      status.style.color = "#ff4d4f";
      return;
    }

    await chrome.storage.local.set({
      serverUrl: parsed.href.replace(/\/+$/, ""),
      apiKey,
    });

    status.textContent = "已保存，正在验证连接...";
    status.style.color = "#1677ff";
    const result = await chrome.runtime.sendMessage({ type: "FORCE_REFRESH" });
    if (result?.ok) {
      status.textContent = "已保存 ✓ 凭证已刷新";
      status.style.color = "#52c41a";
    } else {
      status.textContent = "已保存，但连接验证失败";
      status.style.color = "#ff4d4f";
    }
  });
});

function validateServerUrl(value) {
  if (!value) throw new Error("请输入服务器地址");

  let parsed;
  try {
    parsed = new URL(value);
  } catch {
    throw new Error("服务器地址格式无效");
  }

  const localHosts = new Set(["localhost", "127.0.0.1", "[::1]"]);
  const isSecure = parsed.protocol === "https:";
  const isLocalHttp =
    parsed.protocol === "http:" && localHosts.has(parsed.hostname);
  if (!isSecure && !isLocalHttp) {
    throw new Error("远程服务器必须使用 HTTPS");
  }
  if (parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new Error("地址不能包含账号、查询参数或片段");
  }
  return parsed;
}
