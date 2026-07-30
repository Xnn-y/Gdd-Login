/**
 * popup.js - 弹窗逻辑
 * 显示凭证状态、JWT 剩余时间、服务状态、错误详情、手动刷新
 */

document.addEventListener("DOMContentLoaded", () => {
  const statusDot = document.getElementById("statusDot");
  const statusText = document.getElementById("statusText");
  const jwtRemain = document.getElementById("jwtRemain");
  const lastFetch = document.getElementById("lastFetch");
  const serverAddr = document.getElementById("serverAddr");
  const serviceState = document.getElementById("serviceState");
  const errorBox = document.getElementById("errorBox");
  const errorMsg = document.getElementById("errorMsg");
  const refreshBtn = document.getElementById("refreshBtn");

  // 加载状态
  chrome.storage.local.get(["credentials", "serverUrl", "serviceStatus"], (data) => {
    const cred = data.credentials;
    const status = data.serviceStatus;
    serverAddr.textContent = data.serverUrl || "localhost:8900";

    // ─── 服务状态 ───────────────────────────────────
    if (status) {
      const stateMap = {
        online: { text: "在线", color: "#52c41a" },
        degraded: { text: "降级(缓存)", color: "#faad14" },
        offline: { text: "离线", color: "#ff4d4f" },
      };
      const s = stateMap[status.state] || { text: status.state, color: "#999" };
      serviceState.textContent = s.text;
      serviceState.style.color = s.color;

      // 显示错误信息
      if (status.lastError) {
        errorBox.style.display = "block";
        const errTime = status.lastErrorTime
          ? new Date(status.lastErrorTime).toLocaleTimeString("zh-CN")
          : "";
        errorMsg.textContent = `[${errTime}] ${status.lastError} (连续${status.consecutiveFailures}次)`;
      }
    }

    // ─── 凭证状态 ───────────────────────────────────
    if (!cred || !cred.jwt) {
      statusDot.className = "dot offline";
      statusText.textContent = "未获取凭证";
      return;
    }

    // 计算 JWT 剩余时间
    const now = Math.floor(Date.now() / 1000);
    const remain = cred.expireAt - now;

    if (remain > 0) {
      // 根据服务状态决定显示
      if (status && status.state === "degraded") {
        statusDot.className = "dot degraded";
        statusText.textContent = "降级模式 (缓存凭证)";
      } else {
        statusDot.className = "dot online";
        statusText.textContent = "凭证有效";
      }
      jwtRemain.textContent = formatDuration(remain);
    } else {
      statusDot.className = "dot offline";
      statusText.textContent = "JWT 已过期";
      jwtRemain.textContent = "已过期";
    }

    // 上次拉取时间
    if (cred.fetchedAt) {
      const d = new Date(cred.fetchedAt);
      lastFetch.textContent = d.toLocaleTimeString("zh-CN", {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      });
    }
  });

  // 手动刷新
  refreshBtn.addEventListener("click", () => {
    refreshBtn.disabled = true;
    refreshBtn.textContent = "刷新中...";

    chrome.runtime.sendMessage({ type: "FORCE_REFRESH" }, () => {
      setTimeout(() => {
        refreshBtn.disabled = false;
        refreshBtn.textContent = "手动刷新凭证";
        // 重新加载状态
        window.location.reload();
      }, 1500);
    });
  });
});

function formatDuration(seconds) {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}
