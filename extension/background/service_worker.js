/**
 * service_worker.js - 凭证拉取与请求头注入。
 *
 * 使用 declarativeNetRequest 动态规则修改 /napi/ 请求头，凭证不会再通过
 * DOM CustomEvent 暴露给广大大页面脚本。
 */

const FETCH_ALARM_NAME = "fetch-credentials";
const RETRY_ALARM_NAME = "retry-fetch";
const EXPIRY_ALARM_NAME = "credential-expiry";
const CREDENTIAL_RULE_ID = 1;
const DEFAULT_SERVER = "http://localhost:8900";
const DEFAULT_INTERVAL_MIN = 30;

let _fetching = false;

chrome.runtime.onInstalled.addListener(async () => {
  await protectLocalStorage();
  await restoreCredentialRule();
  await fetchCredentials();
  await ensureAlarm();
});

chrome.runtime.onStartup.addListener(async () => {
  await protectLocalStorage();
  await restoreCredentialRule();
  await fetchCredentials();
  await ensureAlarm();
});

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name === FETCH_ALARM_NAME || alarm.name === RETRY_ALARM_NAME) {
    await fetchCredentials();
    return;
  }
  if (alarm.name === EXPIRY_ALARM_NAME) {
    await clearCredentialRule();
    await setBadge("OFF", "#ff4d4f");
  }
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === "FORCE_REFRESH") {
    fetchCredentials().then((ok) => sendResponse({ ok }));
    return true;
  }
  return false;
});

async function protectLocalStorage() {
  // 禁止未来新增的 content script 直接读取 API Key 和三因子。
  if (chrome.storage.local.setAccessLevel) {
    await chrome.storage.local.setAccessLevel({
      accessLevel: "TRUSTED_CONTEXTS",
    });
  }
}

async function fetchCredentials() {
  if (_fetching) return false;
  _fetching = true;
  try {
    return await doFetchCredentials();
  } finally {
    _fetching = false;
  }
}

async function doFetchCredentials() {
  const { serverUrl, apiKey } = await chrome.storage.local.get([
    "serverUrl",
    "apiKey",
  ]);
  const base = normalizeServerUrl(serverUrl || DEFAULT_SERVER);
  const { _failCount = 0 } = await chrome.storage.local.get(["_failCount"]);

  try {
    const headers = { Accept: "application/json" };
    if (apiKey) headers["X-API-Key"] = apiKey;

    const resp = await fetch(`${base}/credentials`, {
      method: "GET",
      headers,
      cache: "no-store",
    });

    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status}`);
    }

    const data = await resp.json();
    const credentials = {
      userToken: data.userToken,
      deviceId: data.deviceId,
      jwt: data.jwt,
      expireAt: Number(data.expireAt),
      fetchedAt: Date.now(),
    };
    assertValidCredentials(credentials);

    await applyCredentialRule(credentials);
    await scheduleCredentialExpiry(credentials.expireAt);
    await chrome.storage.local.set({
      credentials,
      serviceStatus: {
        state: "online",
        lastSuccess: Date.now(),
        consecutiveFailures: 0,
        lastError: null,
      },
      _failCount: 0,
    });
    await chrome.alarms.clear(RETRY_ALARM_NAME);
    await setBadge("ON", "#52c41a");

    if (_failCount > 0) {
      showNotification("凭证服务已恢复", "已获取新凭证，请求头规则已恢复。");
    }
    return true;
  } catch (err) {
    await handleFetchFailure(err, _failCount + 1);
    return false;
  }
}

async function handleFetchFailure(err, failures) {
  console.error(
    "[GDD] 凭证拉取失败 (连续第%d次):",
    failures,
    err.message
  );

  const { credentials, serviceStatus: previous } =
    await chrome.storage.local.get(["credentials", "serviceStatus"]);
  const nowSec = Math.floor(Date.now() / 1000);
  const cacheValid =
    credentials &&
    Number(credentials.expireAt) > nowSec &&
    credentials.jwt &&
    credentials.userToken &&
    credentials.deviceId;

  await chrome.storage.local.set({
    serviceStatus: {
      state: cacheValid ? "degraded" : "offline",
      lastError: err.message,
      lastErrorTime: Date.now(),
      consecutiveFailures: failures,
      lastSuccess: previous?.lastSuccess || null,
    },
    _failCount: failures,
  });

  if (cacheValid) {
    await applyCredentialRule(credentials);
    await scheduleCredentialExpiry(Number(credentials.expireAt));
    const remainMin = Math.floor((credentials.expireAt - nowSec) / 60);
    await setBadge("!", "#faad14");
    if (failures === 3) {
      showNotification(
        "凭证服务连接异常",
        `当前使用缓存凭证，剩余约 ${remainMin} 分钟。`
      );
    }
  } else {
    await clearCredentialRule();
    await setBadge("OFF", "#ff4d4f");
    if (failures === 1 || failures === 5) {
      showNotification(
        "凭证不可用",
        "服务端不可达且缓存已过期，请检查服务端配置。"
      );
    }
  }

  await chrome.alarms.create(RETRY_ALARM_NAME, { delayInMinutes: 0.5 });
}

function normalizeServerUrl(value) {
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
    throw new Error("远程凭证服务必须使用 HTTPS");
  }
  if (parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new Error("服务器地址不能包含账号、查询参数或片段");
  }

  return parsed.href.replace(/\/+$/, "");
}

function assertValidCredentials(credentials) {
  if (
    !credentials.jwt ||
    !credentials.userToken ||
    !credentials.deviceId ||
    !Number.isFinite(credentials.expireAt)
  ) {
    throw new Error("凭证数据不完整");
  }
  if (credentials.expireAt <= Math.floor(Date.now() / 1000) + 30) {
    throw new Error("服务端返回的凭证已过期或即将过期");
  }
}

async function applyCredentialRule(credentials) {
  assertValidCredentials(credentials);
  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: [CREDENTIAL_RULE_ID],
    addRules: [
      {
        id: CREDENTIAL_RULE_ID,
        priority: 100,
        action: {
          type: "modifyHeaders",
          requestHeaders: [
            {
              header: "Authorization",
              operation: "set",
              value: credentials.jwt,
            },
            {
              header: "x-nbs-user-token",
              operation: "set",
              value: credentials.userToken,
            },
            {
              header: "x-device-id",
              operation: "set",
              value: credentials.deviceId,
            },
          ],
        },
        condition: {
          regexFilter: "^https://guangdada\\.net/napi/",
          resourceTypes: ["xmlhttprequest"],
        },
      },
    ],
  });
}

async function clearCredentialRule() {
  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: [CREDENTIAL_RULE_ID],
  });
  await chrome.alarms.clear(EXPIRY_ALARM_NAME);
}

async function restoreCredentialRule() {
  const { credentials } = await chrome.storage.local.get(["credentials"]);
  try {
    assertValidCredentials(credentials || {});
    await applyCredentialRule(credentials);
    await scheduleCredentialExpiry(Number(credentials.expireAt));
  } catch {
    await clearCredentialRule();
  }
}

async function scheduleCredentialExpiry(expireAt) {
  const when = Math.max(Date.now() + 1000, expireAt * 1000);
  await chrome.alarms.create(EXPIRY_ALARM_NAME, { when });
}

async function ensureAlarm() {
  const existing = await chrome.alarms.get(FETCH_ALARM_NAME);
  if (!existing || existing.periodInMinutes !== DEFAULT_INTERVAL_MIN) {
    await chrome.alarms.create(FETCH_ALARM_NAME, {
      delayInMinutes: DEFAULT_INTERVAL_MIN,
      periodInMinutes: DEFAULT_INTERVAL_MIN,
    });
  }
}

async function setBadge(text, color) {
  await chrome.action.setBadgeText({ text });
  await chrome.action.setBadgeBackgroundColor({ color });
}

function showNotification(title, message) {
  chrome.notifications.create({
    type: "basic",
    iconUrl: "icons/icon128.png",
    title: `GDD: ${title}`,
    message,
  });
}
