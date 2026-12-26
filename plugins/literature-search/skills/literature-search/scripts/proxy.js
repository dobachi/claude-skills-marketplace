/**
 * proxy.js - Make Node's built-in fetch() go through HTTPS_PROXY / HTTP_PROXY.
 *
 * Node's fetch ignores the proxy variables unless told otherwise, so in a sandbox whose
 * only way out is a proxy (claude.ai, many corporate networks) every request fails with
 * "fetch failed" even though curl works. Call setupProxy() before the first fetch():
 *
 *   1. no proxy variable set            -> nothing to do
 *   2. NODE_USE_ENV_PROXY=1 already set -> Node routes fetch itself (NO_PROXY honoured)
 *   3. the undici package is installed  -> its EnvHttpProxyAgent (or ProxyAgent) becomes
 *                                          the global dispatcher, which built-in fetch uses
 *   4. Node >= 22.21 / >= 24            -> re-run this script with NODE_USE_ENV_PROXY=1
 *   5. otherwise                        -> warn on stderr and go direct
 */
"use strict";

const VARS = ["HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"];

function proxyVar() {
  return VARS.find((v) => process.env[v]) || null;
}

function nodeHasEnvProxy() {
  const [maj, min] = process.versions.node.split(".").map(Number);
  return maj >= 24 || (maj === 22 && min >= 21);
}

function setupProxy() {
  const name = proxyVar();
  if (!name || process.env.NODE_USE_ENV_PROXY === "1") return;
  try {
    const undici = require("undici");
    const agent = undici.EnvHttpProxyAgent
      ? new undici.EnvHttpProxyAgent()
      : new undici.ProxyAgent(process.env[name]);
    undici.setGlobalDispatcher(agent);
    return;
  } catch (_) {
    // not installed: fall through
  }
  if (nodeHasEnvProxy()) {
    const { spawnSync } = require("child_process");
    // Node prints an "EnvHttpProxyAgent is experimental" warning for this; it is noise here
    const quiet = ["--disable-warning=UNDICI-EHPA"];
    const r = spawnSync(process.execPath, [...quiet, ...process.execArgv, ...process.argv.slice(1)], {
      stdio: "inherit",
      env: { ...process.env, NODE_USE_ENV_PROXY: "1" },
    });
    process.exit(r.status === null ? 1 : r.status);
  }
  console.error(
    `literature-search: ${name} is set, but Node ${process.version} cannot send fetch() through it ` +
      `(needs Node >= 22.21, or 'npm install undici'). Trying direct connections.`
  );
}

module.exports = { setupProxy };
