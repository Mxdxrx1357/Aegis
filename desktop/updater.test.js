"use strict";

// Run with: node --test updater.test.js
// These tests use a real local HTTP staging release server with a real
// installer file and SHA-256 digest. Electron's dialog and shell are replaced
// by small fakes, so the update and rollback prompt flows run end to end.

const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");

const updater = require("./updater");

function sha256(buffer) {
  return crypto.createHash("sha256").update(buffer).digest("hex");
}

function makeTempDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "aegis-updater-test-"));
}

// routes maps a URL path to { body } for JSON, { file } for bytes, or
// { redirect }. Tests can change routes after start because the handler reads
// the object on every request.
async function startStagingServer(routes = {}) {
  const server = http.createServer((request, response) => {
    const route = routes[request.url];
    if (!route) {
      response.writeHead(404, { "Content-Type": "application/json" });
      response.end("{}");
      return;
    }
    if (route.body !== undefined) {
      response.writeHead(200, { "Content-Type": "application/json" });
      response.end(JSON.stringify(route.body));
      return;
    }
    if (route.redirect) {
      response.writeHead(302, { Location: route.redirect });
      response.end();
      return;
    }
    if (route.file !== undefined) {
      response.writeHead(200, {
        "Content-Type": "application/octet-stream",
        "Content-Length": route.file.length,
      });
      response.end(route.file);
      return;
    }
    response.writeHead(404);
    response.end();
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  return {
    base,
    routes,
    close: () =>
      new Promise((resolve) => {
        server.closeAllConnections?.();
        server.close(resolve);
      }),
  };
}

function makeFakes(dialogAnswers = []) {
  const dialogs = [];
  const openedPaths = [];
  const openedUrls = [];
  const dialog = {
    async showMessageBox(options) {
      dialogs.push(options);
      const next = dialogAnswers.length ? dialogAnswers.shift() : 0;
      return { response: next };
    },
  };
  const shell = {
    async openPath(target) {
      openedPaths.push(target);
      return "";
    },
    async openExternal(url) {
      openedUrls.push(url);
    },
  };
  return { dialog, shell, dialogs, openedPaths, openedUrls };
}

function releasePayload(base, version, installer, extra = {}) {
  return {
    tag_name: `v${version}`,
    html_url: `https://example.test/aegis/releases/v${version}`,
    assets: [
      {
        name: `Aegis Setup ${version}.exe`,
        browser_download_url: `${base}/download/Aegis-Setup-${version}.exe`,
        digest: `sha256:${sha256(installer)}`,
      },
    ],
    ...extra,
  };
}

test("feed URL validation accepts https and loopback http only", () => {
  assert.equal(
    updater.validateFeedUrl("https://updates.example.test/releases/latest"),
    "https://updates.example.test/releases/latest",
  );
  assert.equal(
    updater.validateFeedUrl("http://127.0.0.1:8080/releases/latest"),
    "http://127.0.0.1:8080/releases/latest",
  );
  assert.throws(() => updater.validateFeedUrl("http://updates.example.test/feed"), /https/);
  assert.throws(() => updater.validateFeedUrl("ftp://updates.example.test/feed"), /https/);
  assert.throws(
    () => updater.validateFeedUrl("https://user:secret@updates.example.test/feed"),
    /user name or password/,
  );
  assert.throws(() => updater.validateFeedUrl(""), /Enter an update feed URL/);
  assert.equal(
    updater.validateFeedUrl("https://updates.example.test/releases/tags/v{version}"),
    "https://updates.example.test/releases/tags/v{version}",
  );
});

test("feed URL settings: env wins, saved URL is validated, rollback URL builds from /latest", () => {
  const dir = makeTempDir();
  const settingsPath = path.join(dir, "update-settings.json");
  assert.throws(() => updater.saveFeedSetting(settingsPath, "http://example.test/feed"), /https/);
  updater.saveFeedSetting(settingsPath, "https://updates.example.test/releases/latest");
  assert.equal(
    updater.resolveFeedUrl({ savedUrl: updater.readFeedSettings(settingsPath).feedUrl }),
    "https://updates.example.test/releases/latest",
  );
  assert.equal(
    updater.resolveFeedUrl({
      envUrl: "https://env.example.test/latest",
      savedUrl: "https://saved.example.test/latest",
    }),
    "https://env.example.test/latest",
  );
  assert.equal(updater.resolveFeedUrl({}), updater.DEFAULT_UPDATE_URL);
  assert.equal(
    updater.rollbackFeedUrl("https://updates.example.test/releases/latest", "0.1.0"),
    "https://updates.example.test/releases/tags/0.1.0",
  );
  assert.equal(
    updater.rollbackFeedUrl("https://updates.example.test/tags/v{version}", "0.1.0"),
    "https://updates.example.test/tags/v0.1.0",
  );
  assert.throws(
    () => updater.rollbackFeedUrl("https://updates.example.test/feed", "0.1.0"),
    /latest/,
  );
  updater.saveFeedSetting(settingsPath, "");
  assert.equal(updater.readFeedSettings(settingsPath).feedUrl, undefined);
  fs.rmSync(dir, { recursive: true, force: true });
});

test("version comparison handles releases and prereleases", () => {
  assert.equal(updater.isNewerVersion("0.2.0", "0.1.0"), true);
  assert.equal(updater.isNewerVersion("v0.2.0", "0.10.0"), false);
  assert.equal(updater.isNewerVersion("1.0.0", "1.0.0"), false);
  assert.equal(updater.isNewerVersion("1.0.0", "1.0.0-beta.2"), true);
  assert.equal(updater.isNewerVersion("1.0.0-beta.10", "1.0.0-beta.2"), true);
  assert.equal(updater.isNewerVersion("bad", "1.0.0"), false);
});

test("Update Available downloads, verifies the checksum, opens the installer and saves rollback state", async (t) => {
  const installer = Buffer.from("aegis installer v0.2.0 bytes");
  const previousInstaller = Buffer.from("aegis installer v0.1.0 bytes");
  const dir = makeTempDir();
  const statePath = path.join(dir, "update-state.json");
  const downloadDir = path.join(dir, "downloads");
  const server = await startStagingServer();
  t.after(async () => {
    await server.close();
    fs.rmSync(dir, { recursive: true, force: true });
  });
  server.routes[`/releases/latest`] = {
    body: releasePayload(server.base, "0.2.0", installer),
  };
  server.routes["/download/Aegis-Setup-0.2.0.exe"] = { file: installer };

  const fakes = makeFakes([0]);
  const result = await updater.checkForUpdates({
    currentVersion: "0.1.0",
    savedUrl: `${server.base}/releases/latest`,
    dialog: fakes.dialog,
    shell: fakes.shell,
    statePath,
    downloadDir,
  });
  assert.equal(result.status, "update_available");
  assert.equal(fakes.dialogs.length, 1);
  assert.equal(fakes.dialogs[0].title, "Update Available");
  assert.match(fakes.dialogs[0].message, /Aegis v0\.2\.0 is available/);
  assert.equal(fakes.dialogs[0].buttons[0], "Download and verify installer");
  assert.equal(fakes.openedPaths.length, 1);
  assert.equal(
    fs.readFileSync(fakes.openedPaths[0], "utf8"),
    installer.toString(),
  );
  assert.equal(path.basename(fakes.openedPaths[0]), "Aegis Setup 0.2.0.exe");

  const state = updater.readUpdateState(statePath);
  assert.equal(state.previousVersion, "0.1.0");
  assert.equal(state.version, "0.1.0");
  assert.equal(state.lastCheck.status, "update_available");
  assert.match(state.lastCheck.message, /checksum verified/);
  assert.match(updater.describeLastCheck(state), /Update status: Aegis v0\.2\.0/);

  // Now simulate the new version running: the rollback prompt must find the
  // previous release, verify and open its installer, and keep the saved state.
  server.routes["/releases/tags/0.1.0"] = {
    body: releasePayload(server.base, "0.1.0", previousInstaller),
  };
  server.routes["/download/Aegis-Setup-0.1.0.exe"] = { file: previousInstaller };
  const rollbackDialog = makeFakes([0]);
  const rollback = await updater.rollbackUpdate({
    currentVersion: "0.2.0",
    savedUrl: `${server.base}/releases/latest`,
    dialog: rollbackDialog.dialog,
    shell: rollbackDialog.shell,
    statePath,
    downloadDir,
  });
  assert.equal(rollback.status, "rollback_downloaded");
  assert.equal(rollbackDialog.dialogs[0].title, "Roll Back Update");
  assert.equal(rollbackDialog.dialogs[0].message, "Reinstall Aegis 0.1.0?");
  assert.equal(rollbackDialog.openedPaths.length, 1);
  assert.equal(
    fs.readFileSync(rollbackDialog.openedPaths[0], "utf8"),
    previousInstaller.toString(),
  );
  const afterRollback = updater.readUpdateState(statePath);
  assert.equal(afterRollback.previousVersion, "0.1.0");
  assert.equal(afterRollback.version, "0.2.0");
});

test("a changed installer fails the checksum check and is deleted", async (t) => {
  const good = Buffer.from("genuine installer bytes");
  const tampered = Buffer.from("changed installer bytes!!");
  const dir = makeTempDir();
  const statePath = path.join(dir, "update-state.json");
  const downloadDir = path.join(dir, "downloads");
  const server = await startStagingServer();
  t.after(async () => {
    await server.close();
    fs.rmSync(dir, { recursive: true, force: true });
  });
  server.routes["/releases/latest"] = {
    body: releasePayload(server.base, "0.3.0", good),
  };
  server.routes["/download/Aegis-Setup-0.3.0.exe"] = { file: tampered };

  const fakes = makeFakes([0, 0]);
  const result = await updater.checkForUpdates({
    currentVersion: "0.1.0",
    savedUrl: `${server.base}/releases/latest`,
    dialog: fakes.dialog,
    shell: fakes.shell,
    statePath,
    downloadDir,
  });
  assert.equal(result.status, "update_available");
  assert.equal(fakes.openedPaths.length, 0);
  assert.equal(fakes.dialogs.length, 2);
  assert.equal(fakes.dialogs[1].message, "Could not download the update.");
  assert.match(fakes.dialogs[1].detail, /Checksum mismatch/);
  const downloads = fs.existsSync(downloadDir) ? fs.readdirSync(downloadDir) : [];
  assert.deepEqual(downloads, []);
  assert.equal(updater.readUpdateState(statePath).lastCheck.status, "error");
});

test("missing release and up-to-date results are recorded for the status line", async (t) => {
  const dir = makeTempDir();
  const statePath = path.join(dir, "update-state.json");
  const server = await startStagingServer();
  t.after(async () => {
    await server.close();
    fs.rmSync(dir, { recursive: true, force: true });
  });
  server.routes["/releases/latest"] = {
    body: releasePayload(server.base, "0.1.0", Buffer.from("x")),
  };
  const missing = await updater.checkForUpdates({
    currentVersion: "0.1.0",
    savedUrl: `${server.base}/no-such-release`,
    dialog: makeFakes().dialog,
    shell: makeFakes().shell,
    statePath,
    downloadDir: path.join(dir, "downloads"),
    silent: true,
  });
  assert.equal(missing.status, "no_release");
  assert.equal(updater.readUpdateState(statePath).lastCheck.status, "no_release");
  assert.match(
    updater.describeLastCheck(updater.readUpdateState(statePath)),
    /no public release/,
  );

  const silent = makeFakes();
  const upToDate = await updater.checkForUpdates({
    currentVersion: "0.1.0",
    savedUrl: `${server.base}/releases/latest`,
    dialog: silent.dialog,
    shell: silent.shell,
    statePath,
    downloadDir: path.join(dir, "downloads"),
    silent: true,
  });
  assert.equal(upToDate.status, "up_to_date");
  assert.equal(silent.dialogs.length, 0, "silent check must not show a dialog");
  assert.equal(updater.readUpdateState(statePath).lastCheck.status, "up_to_date");
  assert.match(
    updater.describeLastCheck(updater.readUpdateState(statePath)),
    /up to date/,
  );
});

test("release page fallback is used when no checksum is published; rollback without a previous version is reported", async (t) => {
  const dir = makeTempDir();
  const statePath = path.join(dir, "update-state.json");
  const server = await startStagingServer();
  t.after(async () => {
    await server.close();
    fs.rmSync(dir, { recursive: true, force: true });
  });
  server.routes["/releases/latest"] = {
    body: {
      tag_name: "v0.4.0",
      html_url: "https://example.test/aegis/releases/v0.4.0",
      assets: [
        {
          name: "Aegis Setup 0.4.0.exe",
          browser_download_url: "https://example.test/download/setup.exe",
        },
      ],
    },
  };
  const fakes = makeFakes([0]);
  const result = await updater.checkForUpdates({
    currentVersion: "0.1.0",
    savedUrl: `${server.base}/releases/latest`,
    dialog: fakes.dialog,
    shell: fakes.shell,
    statePath,
    downloadDir: path.join(dir, "downloads"),
  });
  assert.equal(result.status, "update_available");
  assert.deepEqual(fakes.dialogs[0].buttons, ["Open release page", "Later"]);
  assert.match(
    fakes.dialogs[0].detail,
    /no installer with a published SHA-256 checksum/,
  );
  assert.deepEqual(fakes.openedUrls, ["https://example.test/aegis/releases/v0.4.0"]);
  assert.equal(fakes.openedPaths.length, 0);

  const freshState = path.join(dir, "fresh-state.json");
  const rollbackFakes = makeFakes();
  const rollback = await updater.rollbackUpdate({
    currentVersion: "0.1.0",
    savedUrl: `${server.base}/releases/latest`,
    dialog: rollbackFakes.dialog,
    shell: rollbackFakes.shell,
    statePath: freshState,
    downloadDir: path.join(dir, "downloads"),
  });
  assert.equal(rollback.status, "no_previous_version");
  assert.equal(rollbackFakes.dialogs[0].message, "No previous version is recorded.");
});
