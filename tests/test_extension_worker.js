"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

let lastRuleUpdate = null;

function eventStub() {
  return { addListener() {} };
}

const context = {
  console,
  URL,
  Set,
  Date,
  Math,
  Number,
  Error,
  chrome: {
    runtime: {
      onInstalled: eventStub(),
      onStartup: eventStub(),
      onMessage: eventStub(),
    },
    alarms: {
      onAlarm: eventStub(),
      create: async () => {},
      clear: async () => true,
      get: async () => null,
    },
    storage: {
      local: {
        get: async () => ({}),
        set: async () => {},
        setAccessLevel: async () => {},
      },
    },
    declarativeNetRequest: {
      updateDynamicRules: async (update) => {
        lastRuleUpdate = update;
      },
    },
    action: {
      setBadgeText: async () => {},
      setBadgeBackgroundColor: async () => {},
    },
    notifications: {
      create: () => {},
    },
  },
};

vm.createContext(context);
const workerPath = path.join(
  __dirname,
  "..",
  "extension",
  "background",
  "service_worker.js"
);
const workerSource = fs.readFileSync(workerPath, "utf8");
assert.match(
  workerSource,
  /const DEFAULT_SERVER = "https:\/\/glin\.v-ma\.com";/
);
vm.runInContext(workerSource, context, {
  filename: workerPath,
});

assert.equal(
  context.normalizeServerUrl("https://gdd.example.com/"),
  "https://gdd.example.com"
);
assert.equal(
  context.normalizeServerUrl("http://127.0.0.1:8900"),
  "http://127.0.0.1:8900"
);
assert.throws(
  () => context.normalizeServerUrl("http://gdd.example.com"),
  /HTTPS/
);

const credentials = {
  jwt: "jwt-value",
  userToken: "token-value",
  deviceId: "device-value",
  expireAt: Math.floor(Date.now() / 1000) + 3600,
};

(async () => {
  await context.applyCredentialRule(credentials);
  assert.deepEqual(Array.from(lastRuleUpdate.removeRuleIds), [1]);
  assert.equal(lastRuleUpdate.addRules.length, 1);

  const rule = lastRuleUpdate.addRules[0];
  assert.equal(rule.action.type, "modifyHeaders");
  assert.equal(
    rule.condition.regexFilter,
    "^https://guangdada\\.net/napi/"
  );

  const headers = Object.fromEntries(
    rule.action.requestHeaders.map((item) => [item.header, item.value])
  );
  assert.equal(headers.Authorization, "jwt-value");
  assert.equal(headers["x-nbs-user-token"], "token-value");
  assert.equal(headers["x-device-id"], "device-value");

  console.log("extension worker tests passed");
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
