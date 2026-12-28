"use strict";

// Update checks, verified installer downloads and rollback state for the
// desktop app. Electron's dialog and shell objects are passed in, so Node
// tests can drive the same flows against a local staging release server.

const crypto = require("crypto");
const fs = require("fs");
const http = require("http");
const https = require("https");
const path = require("path");

const DEFAULT_UPDATE_URL =
  "https://api.github.com/repos/Mxdxrx1357/Aegis/releases/latest";
const MAX_FEED_BYTES = 200000;
const MAX_INSTALLER_BYTES = 512 * 1024 * 1024;
const MAX_REDIRECTS = 5;

function parseVersion(value) {
  const match = String(value || "")
    .trim()
    .replace(/^v/i, "")
    .match(/^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$/);
  if (!match) return null;
  return {
    parts: [Number(match[1]), Number(match[2]), Number(match[3])],
    prerelease: match[4] || "",
  };
}

function comparePrerelease(left, right) {
  if (left === right) return 0;
  if (!left) return 1;
  if (!right) return -1;
  const a = left.split(".");
  const b = right.split(".");
  const length = Math.max(a.length, b.length);
  for (let index = 0; index < length; index += 1) {
    if (a[index] === undefined) return -1;
    if (b[index] === undefined) return 1;
    const aNumber = /^\d+$/.test(a[index]) ? Number(a[index]) : null;
    const bNumber = /^\d+$/.test(b[index]) ? Number(b[index]) : null;
    if (aNumber !== null && bNumber !== null) {
      if (aNumber !== bNumber) return aNumber < bNumber ? -1 : 1;
      continue;
    }
    if (aNumber !== null) return -1;
    if (bNumber !== null) return 1;
    if (a[index] !== b[index]) return a[index] < b[index] ? -1 : 1;
  }
  return 0;
}

function isNewerVersion(candidate, current) {
  const next = parseVersion(candidate);
  const now = parseVersion(current);
  if (!next || !now) return false;
  for (let index = 0; index < 3; index += 1) {
    if (next.parts[index] !== now.parts[index]) {
      return next.parts[index] > now.parts[index];
    }
  }
  return comparePrerelease(next.prerelease, now.prerelease) > 0;
}

function isLoopbackHost(hostname) {
  const host = String(hostname || "")
    .toLowerCase()
    .replace(/^\[|\]$/g, "");
  return host === "127.0.0.1" || host === "localhost" || host === "::1";
}

function validateFeedUrl(value) {
  const text = String(value || "").trim();
  if (!text) throw new Error("Enter an update feed URL.");
  let url;
  try {
    url = new URL(text.replace(/\{version\}/g, "0.0.0"));
  } catch {
    throw new Error("Enter a full URL that starts with https://.");
  }
  if (url.protocol !== "https:" && !(url.protocol === "http:" && isLoopbackHost(url.hostname))) {
    throw new Error("Use an https URL. Plain http is allowed only for localhost.");
  }
  if (url.username || url.password) {
    throw new Error("The update feed URL cannot contain a user name or password.");
  }
  return text;
}

function resolveFeedUrl({ envUrl, savedUrl } = {}) {
  if (envUrl && String(envUrl).trim()) return validateFeedUrl(envUrl);
  if (savedUrl && String(savedUrl).trim()) return validateFeedUrl(savedUrl);
  return DEFAULT_UPDATE_URL;
}

function rollbackFeedUrl(feedUrl, version) {
  const base = validateFeedUrl(feedUrl);
  if (base.includes("{version}")) {
    return base.split("{version}").join(encodeURIComponent(version));
  }
  if (/\/latest(\?.*)?$/.test(base)) {
    return base.replace(/\/latest(\?.*)?$/, `/tags/${encodeURIComponent(version)}`);
  }
  throw new Error(
    "The update feed URL needs a /latest path or a {version} placeholder to find a previous release.",
  );
}

function readJsonFile(filePath) {
  try {
    return JSON.parse(fs.readFileSync(filePath, "utf8"));
  } catch {
    return {};
  }
}

function writeJsonFile(filePath, data) {
  try {
    fs.mkdirSync(path.dirname(filePath), { recursive: true });
    fs.writeFileSync(filePath, JSON.stringify(data, null, 2));
    return true;
  } catch {
    return false;
  }
}

function readUpdateState(statePath) {
  return readJsonFile(statePath);
}

function writeUpdateState(statePath, state) {
  return writeJsonFile(statePath, state);
}

function recordRollbackState(state, currentVersion) {
  if (!state.version) {
    return { ...state, previousVersion: currentVersion, version: currentVersion };
  }
  if (state.version !== currentVersion) {
    return { ...state, previousVersion: state.version, version: currentVersion };
  }
  return state;
}

function rememberRollback(statePath, currentVersion) {
  const state = readUpdateState(statePath);
  const next = recordRollbackState(state, currentVersion);
  if (next !== state) writeUpdateState(statePath, next);
  return next;
}

function readFeedSettings(settingsPath) {
  return readJsonFile(settingsPath);
}

function saveFeedSetting(settingsPath, rawUrl) {
  const state = readFeedSettings(settingsPath);
  const text = String(rawUrl || "").trim();
  let next;
  if (!text) {
    next = { ...state };
    delete next.feedUrl;
  } else {
    next = { ...state, feedUrl: validateFeedUrl(text) };
  }
  if (!writeJsonFile(settingsPath, next)) {
    throw new Error("Could not save the update settings.");
  }
  return next;
}

function saveCheckResult(statePath, result) {
  const state = readUpdateState(statePath);
  const next = {
    ...state,
    lastCheck: { at: new Date().toISOString(), ...result },
  };
  writeUpdateState(statePath, next);
  return next;
}

function describeLastCheck(state) {
  const last = state && state.lastCheck;
  if (!last || !last.at) return "Update status: not checked yet";
  const when = String(last.at).replace("T", " ").slice(0, 16);
  if (last.status === "error") {
    return `Update status: check failed (${last.message || "unknown error"})`;
  }
  if (last.status === "update_available") {
    return `Update status: ${last.message || "update available"} (${when})`;
  }
  if (last.status === "no_release") {
    return `Update status: the feed has no public release (${when})`;
  }
  if (last.status === "up_to_date") {
    return `Update status: up to date (${when})`;
  }
  return `Update status: ${last.status || "unknown"} (${when})`;
}

function releaseVersion(release) {
  return String((release && (release.tag_name || release.version)) || "").trim();
}

function releasePage(release) {
  const page = String((release && (release.html_url || release.url)) || "");
  return /^https?:\/\//i.test(page) ? page : "";
}

function chooseInstallerAsset(release) {
  const assets = Array.isArray(release && release.assets) ? release.assets : [];
  const candidates = assets.filter(
    (asset) =>
      asset &&
      typeof asset.name === "string" &&
      /\.(exe|msi|dmg|appimage|deb)$/i.test(asset.name),
  );
  return candidates.find((asset) => /setup/i.test(asset.name)) || candidates[0] || null;
}

function sha256FromAsset(asset) {
  if (!asset) return "";
  const match = String(asset.digest || "")
    .trim()
    .toLowerCase()
    .match(/^sha256:([0-9a-f]{64})$/);
  if (match) return match[1];
  const plain = String(asset.sha256 || "")
    .trim()
    .toLowerCase();
  return /^[0-9a-f]{64}$/.test(plain) ? plain : "";
}

function installerDownloadPlan(release, version) {
  const asset = chooseInstallerAsset(release);
  if (!asset) return null;
  const sha256 = sha256FromAsset(asset);
  const rawUrl = String(asset.browser_download_url || asset.url || "");
  if (!sha256 || !rawUrl) return null;
  let url;
  try {
    url = new URL(rawUrl);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" && !(url.protocol === "http:" && isLoopbackHost(url.hostname))) {
    return null;
  }
  const rawName = path.basename(String(asset.name || `Aegis-${version}.exe`));
  const fileName = rawName.replace(/[^A-Za-z0-9._ -]/g, "_") || `Aegis-${version}.exe`;
  return { url: rawUrl, sha256, fileName };
}

function sendRequest(rawUrl, { headers = {}, timeoutMs = 10000, redirects = MAX_REDIRECTS } = {}) {
  return new Promise((resolve, reject) => {
    let url;
    try {
      url = new URL(rawUrl);
    } catch {
      reject(new Error(`Invalid URL: ${rawUrl}`));
      return;
    }
    if (url.protocol !== "https:" && !(url.protocol === "http:" && isLoopbackHost(url.hostname))) {
      reject(new Error("Downloads must use https. Plain http is allowed only for localhost."));
      return;
    }
    const client = url.protocol === "https:" ? https : http;
    const request = client.get(url, { headers }, (response) => {
      const status = response.statusCode || 0;
      if (status >= 300 && status < 400 && response.headers.location) {
        response.resume();
        if (redirects <= 0) {
          reject(new Error("Too many redirects."));
          return;
        }
        const next = new URL(response.headers.location, url).toString();
        sendRequest(next, { headers, timeoutMs, redirects: redirects - 1 }).then(resolve, reject);
        return;
      }
      resolve({ response, request });
    });
    request.setTimeout(timeoutMs, () => request.destroy(new Error("The request timed out.")));
    request.on("error", reject);
  });
}

async function fetchJson(url, { headers = {}, timeoutMs = 10000 } = {}) {
  const { response, request } = await sendRequest(url, {
    headers: { Accept: "application/json", "User-Agent": "Aegis-Updater", ...headers },
    timeoutMs,
  });
  if (response.statusCode === 404) {
    response.resume();
    return null;
  }
  if (response.statusCode !== 200) {
    response.resume();
    throw new Error(`Update server returned HTTP ${response.statusCode}.`);
  }
  let body = "";
  response.setEncoding("utf8");
  await new Promise((resolve, reject) => {
    response.on("data", (chunk) => {
      body += chunk;
      if (body.length > MAX_FEED_BYTES) {
        request.destroy();
        reject(new Error("Update server returned too much data."));
      }
    });
    response.on("end", resolve);
    response.on("error", reject);
  });
  try {
    return JSON.parse(body);
  } catch {
    throw new Error("Update server returned invalid data.");
  }
}

async function downloadFile(url, destPath, { headers = {}, timeoutMs = 30000 } = {}) {
  const { response } = await sendRequest(url, {
    headers: { "User-Agent": "Aegis-Updater", ...headers },
    timeoutMs,
  });
  if (response.statusCode !== 200) {
    response.resume();
    throw new Error(`Download server returned HTTP ${response.statusCode}.`);
  }
  const length = Number(response.headers["content-length"] || 0);
  if (length > MAX_INSTALLER_BYTES) {
    response.resume();
    throw new Error("The installer file is too large.");
  }
  fs.mkdirSync(path.dirname(destPath), { recursive: true });
  const tempPath = `${destPath}.part`;
  await new Promise((resolve, reject) => {
    const out = fs.createWriteStream(tempPath);
    let received = 0;
    let failed = false;
    const fail = (error) => {
      if (failed) return;
      failed = true;
      response.destroy();
      out.destroy();
      fs.rm(tempPath, { force: true }, () => reject(error));
    };
    response.on("data", (chunk) => {
      received += chunk.length;
      if (received > MAX_INSTALLER_BYTES) fail(new Error("The installer file is too large."));
    });
    response.on("error", fail);
    out.on("error", fail);
    out.on("finish", () => {
      if (!failed) resolve();
    });
    response.pipe(out);
  });
  fs.renameSync(tempPath, destPath);
  return destPath;
}

function verifyFileSha256(filePath, expectedHex) {
  const expected = String(expectedHex || "")
    .trim()
    .toLowerCase();
  if (!/^[0-9a-f]{64}$/.test(expected)) {
    throw new Error("The release has no valid SHA-256 checksum.");
  }
  const hash = crypto.createHash("sha256");
  const descriptor = fs.openSync(filePath, "r");
  try {
    const buffer = Buffer.allocUnsafe(1024 * 1024);
    let bytesRead = 0;
    while ((bytesRead = fs.readSync(descriptor, buffer, 0, buffer.length, null)) > 0) {
      hash.update(buffer.subarray(0, bytesRead));
    }
  } finally {
    fs.closeSync(descriptor);
  }
  const actual = hash.digest("hex");
  const matches =
    actual.length === expected.length &&
    crypto.timingSafeEqual(Buffer.from(actual, "utf8"), Buffer.from(expected, "utf8"));
  return { actual, matches };
}

async function downloadVerifiedInstaller(plan, downloadDir) {
  fs.mkdirSync(downloadDir, { recursive: true });
  const target = path.join(downloadDir, plan.fileName);
  try {
    await downloadFile(plan.url, target);
    const result = verifyFileSha256(target, plan.sha256);
    if (!result.matches) {
      throw new Error(
        `Checksum mismatch: expected ${plan.sha256}, got ${result.actual}.`,
      );
    }
    return target;
  } catch (error) {
    fs.rmSync(target, { force: true });
    fs.rmSync(`${target}.part`, { force: true });
    throw error;
  }
}

async function downloadAndOpenInstaller({ plan, downloadDir, shell, log }) {
  const filePath = await downloadVerifiedInstaller(plan, downloadDir);
  log(`Downloaded and verified installer: ${filePath}`);
  if (shell && shell.openPath) {
    const openError = await shell.openPath(filePath);
    if (openError) throw new Error(openError);
  }
  return filePath;
}

async function checkForUpdates({
  currentVersion,
  envUrl,
  savedUrl,
  dialog,
  shell,
  statePath,
  downloadDir,
  silent = false,
  log = () => {},
} = {}) {
  const record = (status, message, extra = {}) => {
    saveCheckResult(statePath, { status, message, currentVersion, ...extra });
  };
  try {
    const feedUrl = resolveFeedUrl({ envUrl, savedUrl });
    const release = await fetchJson(feedUrl, {
      headers: { "User-Agent": `Aegis/${currentVersion}` },
    });
    if (!release) {
      record("no_release", "No releases are published on the update feed yet.");
      log("No public release found on the update feed.");
      if (!silent && dialog) {
        await dialog.showMessageBox({
          type: "info",
          title: "Check for Updates",
          message: "No updates are published yet.",
          detail: `Version ${currentVersion} is installed. The update feed has no public release.`,
        });
      }
      return { status: "no_release" };
    }
    const version = releaseVersion(release);
    if (!version) throw new Error("The update data has no version.");
    if (isNewerVersion(version, currentVersion)) {
      const plan = installerDownloadPlan(release, version);
      const page = releasePage(release);
      const detail = plan
        ? `You have version ${currentVersion}. Aegis downloads the installer and checks its SHA-256 checksum before it opens. The checksum must match the one in the release.`
        : `You have version ${currentVersion}. The release has no installer with a published SHA-256 checksum, so Aegis opens the release page. Check the download there before you run it.`;
      const buttons = plan
        ? ["Download and verify installer", "Open release page", "Later"]
        : ["Open release page", "Later"];
      let choice = 0;
      if (dialog) {
        const result = await dialog.showMessageBox({
          type: "info",
          title: "Update Available",
          message: `Aegis ${version} is available.`,
          detail,
          buttons,
          defaultId: 0,
          cancelId: buttons.length - 1,
        });
        choice = Number(result && result.response) || 0;
      }
      const picked = buttons[choice] || "Later";
      if (picked === "Download and verify installer" && plan) {
        try {
          const filePath = await downloadAndOpenInstaller({
            plan,
            downloadDir,
            shell,
            log,
          });
          rememberRollback(statePath, currentVersion);
          record(
            "update_available",
            `Aegis ${version} is available; installer downloaded and checksum verified.`,
            { latestVersion: version, downloaded: plan.fileName },
          );
          log(`Verified Aegis ${version} installer: ${filePath}`);
        } catch (error) {
          record(
            "error",
            `Could not download or verify Aegis ${version}: ${error.message}`,
            { latestVersion: version },
          );
          log(`Update download failed: ${error.message}`);
          if (!silent && dialog) {
            await dialog.showMessageBox({
              type: "warning",
              title: "Check for Updates",
              message: "Could not download the update.",
              detail: `${error.message}`,
            });
          }
        }
        return { status: "update_available", version };
      }
      if (picked === "Open release page" && page) {
        rememberRollback(statePath, currentVersion);
        if (shell && shell.openExternal) shell.openExternal(page).catch(() => undefined);
      }
      record("update_available", `Aegis ${version} is available.`, {
        latestVersion: version,
      });
      return { status: "update_available", version };
    }
    record("up_to_date", `You have the latest version (${currentVersion}).`, {
      latestVersion: version,
    });
    log(`Aegis ${currentVersion} is up to date.`);
    if (!silent && dialog) {
      await dialog.showMessageBox({
        type: "info",
        title: "Check for Updates",
        message: "You have the latest version.",
        detail: `Version ${currentVersion} is installed.`,
      });
    }
    return { status: "up_to_date" };
  } catch (error) {
    record("error", error.message);
    log(`Update check failed: ${error.message}`);
    if (!silent && dialog) {
      await dialog.showMessageBox({
        type: "warning",
        title: "Check for Updates",
        message: "Could not check for updates.",
        detail: `${error.message}\nCheck your internet connection and try again.`,
      });
    }
    return { status: "error", error };
  }
}

async function rollbackUpdate({
  currentVersion,
  envUrl,
  savedUrl,
  dialog,
  shell,
  statePath,
  downloadDir,
  log = () => {},
} = {}) {
  try {
    const state = rememberRollback(statePath, currentVersion);
    const target = state.previousVersion;
    if (!target || target === currentVersion) {
      if (dialog) {
        await dialog.showMessageBox({
          type: "info",
          title: "Roll Back Update",
          message: "No previous version is recorded.",
          detail: `Version ${currentVersion} is installed.`,
        });
      }
      return { status: "no_previous_version" };
    }
    const feedUrl = resolveFeedUrl({ envUrl, savedUrl });
    const url = rollbackFeedUrl(feedUrl, target);
    const release = await fetchJson(url, {
      headers: { "User-Agent": `Aegis/${currentVersion}` },
    });
    const page = releasePage(release);
    if (!release || !page) throw new Error("No download page found for the previous version.");
    const version = releaseVersion(release) || target;
    const plan = installerDownloadPlan(release, version);
    const buttons = plan
      ? ["Download and verify installer", "Open download page", "Cancel"]
      : ["Open download page", "Cancel"];
    let choice = 0;
    if (dialog) {
      const result = await dialog.showMessageBox({
        type: "info",
        title: "Roll Back Update",
        message: `Reinstall Aegis ${target}?`,
        detail: plan
          ? "Aegis downloads the previous installer and checks its SHA-256 checksum before it opens."
          : "Open the previous release page and download its installer.",
        buttons,
        defaultId: 0,
        cancelId: buttons.length - 1,
      });
      choice = Number(result && result.response) || 0;
    }
    const picked = buttons[choice] || "Cancel";
    if (picked === "Download and verify installer" && plan) {
      try {
        const filePath = await downloadAndOpenInstaller({
          plan,
          downloadDir,
          shell,
          log,
        });
        log(`Verified Aegis ${target} rollback installer: ${filePath}`);
        return { status: "rollback_downloaded", version: target };
      } catch (error) {
        log(`Rollback download failed: ${error.message}`);
        if (dialog) {
          await dialog.showMessageBox({
            type: "warning",
            title: "Roll Back Update",
            message: "Could not download the previous release.",
            detail: `${error.message}`,
          });
        }
        return { status: "error", error };
      }
    }
    if (picked === "Open download page" && /^https?:\/\//i.test(page)) {
      if (shell && shell.openExternal) shell.openExternal(page).catch(() => undefined);
      return { status: "rollback_page", version: target };
    }
    return { status: "cancelled" };
  } catch (error) {
    log(`Rollback failed: ${error.message}`);
    if (dialog) {
      await dialog.showMessageBox({
        type: "warning",
        title: "Roll Back Update",
        message: "Could not load the previous release.",
        detail: `${error.message}`,
      });
    }
    return { status: "error", error };
  }
}

module.exports = {
  DEFAULT_UPDATE_URL,
  parseVersion,
  isNewerVersion,
  validateFeedUrl,
  resolveFeedUrl,
  rollbackFeedUrl,
  readJsonFile,
  writeJsonFile,
  readUpdateState,
  writeUpdateState,
  recordRollbackState,
  rememberRollback,
  readFeedSettings,
  saveFeedSetting,
  saveCheckResult,
  describeLastCheck,
  releaseVersion,
  releasePage,
  chooseInstallerAsset,
  sha256FromAsset,
  installerDownloadPlan,
  fetchJson,
  downloadFile,
  verifyFileSha256,
  downloadVerifiedInstaller,
  checkForUpdates,
  rollbackUpdate,
};
