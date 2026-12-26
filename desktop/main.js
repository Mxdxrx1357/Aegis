const { app, BrowserWindow, dialog, ipcMain, Menu, Notification, shell } = require("electron");
const { spawn } = require("child_process");
const fs = require("fs");
const http = require("http");
const net = require("net");
const path = require("path");

const updater = require("./updater");

let mainWindow = null;
let backend = null;
let backendError = null;
let backendStderr = "";
let backendLog = null;
let logPath = "";
let baseUrl = "";
let backendPort = 0;
let quitting = false;
let startupComplete = false;
let updateCheckRunning = false;

function isSafeMode() {
  return process.env.AEGIS_SAFE_MODE === "1";
}

function restartWithSafeMode(enabled) {
  const env = { ...process.env };
  if (enabled) env.AEGIS_SAFE_MODE = "1";
  else delete env.AEGIS_SAFE_MODE;
  app.relaunch({ args: process.argv.slice(1), env });
  app.exit(0);
}

function updateStatePath() {
  return path.join(app.getPath("userData"), "update-state.json");
}

function updateSettingsPath() {
  return path.join(app.getPath("userData"), "update-settings.json");
}

function updateDownloadDir() {
  return path.join(app.getPath("temp"), "aegis-updates");
}

function savedFeedUrl() {
  return updater.readFeedSettings(updateSettingsPath()).feedUrl || "";
}

function currentFeedUrl() {
  return updater.resolveFeedUrl({
    envUrl: process.env.AEGIS_UPDATE_URL,
    savedUrl: savedFeedUrl(),
  });
}

function updateStatusLabel() {
  return updater.describeLastCheck(updater.readUpdateState(updateStatePath()));
}

function updateFeedLabel() {
  try {
    return `Update feed: ${currentFeedUrl()}`;
  } catch (error) {
    return `Update feed: invalid (${error.message})`;
  }
}

function updateLog(line) {
  writeLog("UPD ", `${line}\n`);
}

async function rollbackUpdate() {
  await updater.rollbackUpdate({
    currentVersion: app.getVersion(),
    envUrl: process.env.AEGIS_UPDATE_URL,
    savedUrl: savedFeedUrl(),
    dialog,
    shell,
    statePath: updateStatePath(),
    downloadDir: updateDownloadDir(),
    log: updateLog,
  });
  setupMenu();
}

let feedSettingsWindow = null;

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function feedSettingsHtml() {
  const envUrl = (process.env.AEGIS_UPDATE_URL || "").trim();
  const saved = savedFeedUrl();
  const value = saved || updater.DEFAULT_UPDATE_URL;
  const envNote = envUrl
    ? `<p class="warn">AEGIS_UPDATE_URL is set to <code>${escapeHtml(envUrl)}</code>. The environment variable overrides this setting.</p>`
    : "";
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Update Feed URL</title>
<style>
  body { font-family: Segoe UI, system-ui, sans-serif; margin: 0; padding: 20px; background: #f6f7f9; color: #1c2530; }
  h1 { font-size: 18px; margin: 0 0 8px; }
  p { font-size: 13px; color: #5d6b7a; margin: 0 0 10px; }
  .warn { color: #8a4b00; }
  input { width: 100%; box-sizing: border-box; padding: 8px 10px; font: inherit; border: 1px solid #d8dee6; border-radius: 6px; }
  .row { display: flex; gap: 10px; justify-content: flex-end; margin-top: 16px; }
  button { font: inherit; border-radius: 6px; padding: 8px 14px; border: 1px solid #1f5fbf; background: #1f5fbf; color: #fff; cursor: pointer; }
  button.secondary { background: transparent; color: #1f5fbf; }
  #error { color: #a4262c; font-size: 13px; min-height: 18px; margin-top: 8px; }
</style>
</head>
<body>
<h1>Update feed URL</h1>
<p>Enter an https URL that returns a release JSON object with <code>tag_name</code> and <code>html_url</code>. GitHub feeds use the form <code>https://api.github.com/repos/OWNER/REPO/releases/latest</code>. Plain http is allowed only for localhost. Clear the field to use the built-in default.</p>
${envNote}
<input id="feed-url" spellcheck="false" value="${escapeHtml(value)}">
<div id="error"></div>
<div class="row">
  <button type="button" class="secondary" id="cancel">Cancel</button>
  <button type="button" id="save">Save</button>
</div>
<script>
  const input = document.getElementById("feed-url");
  const errorBox = document.getElementById("error");
  document.getElementById("save").addEventListener("click", async () => {
    errorBox.textContent = "";
    const result = await window.aegisUpdate.save(input.value);
    if (result.ok) { window.aegisUpdate.close(); } else { errorBox.textContent = result.error || "Could not save the URL."; }
  });
  document.getElementById("cancel").addEventListener("click", () => window.aegisUpdate.close());
</script>
</body>
</html>`;
}

function showFeedSettingsWindow() {
  if (feedSettingsWindow && !feedSettingsWindow.isDestroyed()) {
    feedSettingsWindow.focus();
    return;
  }
  feedSettingsWindow = new BrowserWindow({
    width: 560,
    height: 400,
    parent: mainWindow || undefined,
    modal: true,
    resizable: false,
    minimizable: false,
    maximizable: false,
    title: "Update Feed URL",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      preload: path.join(__dirname, "preload.js"),
    },
  });
  feedSettingsWindow.setMenuBarVisibility(false);
  feedSettingsWindow.loadURL(
    `data:text/html;charset=utf-8,${encodeURIComponent(feedSettingsHtml())}`,
  );
  feedSettingsWindow.on("closed", () => {
    feedSettingsWindow = null;
  });
}

ipcMain.handle("update-feed:save", (event, rawUrl) => {
  if (!feedSettingsWindow || event.sender !== feedSettingsWindow.webContents) {
    return { ok: false, error: "This window cannot change the update feed." };
  }
  try {
    updater.saveFeedSetting(updateSettingsPath(), rawUrl);
    setupMenu();
    return { ok: true };
  } catch (error) {
    return { ok: false, error: error.message };
  }
});

ipcMain.handle("update-feed:close", (event) => {
  if (feedSettingsWindow && event.sender === feedSettingsWindow.webContents) {
    feedSettingsWindow.close();
  }
});

ipcMain.handle("desktop:notify", (event, payload) => {
  const title = String(payload?.title || "Aegis");
  const body = String(payload?.body || "");
  if (Notification && Notification.isSupported && Notification.isSupported()) {
    const notification = new Notification({ title, body });
    notification.show();
  }
  return { ok: true };
});

app.setAppUserModelId("com.aegis.desktop");

function dataFolder() {
  return path.join(process.env.LOCALAPPDATA || app.getPath("home"), "Aegis");
}

function loadWindowState() {
  const fallback = { width: 1280, height: 800, x: null, y: null, isMaximized: false };
  try {
    const file = path.join(app.getPath("userData"), "window-state.json");
    const data = JSON.parse(fs.readFileSync(file, "utf8"));
    const width = Number(data.width);
    const height = Number(data.height);
    const x = data.x === null || data.x === undefined ? null : Number(data.x);
    const y = data.y === null || data.y === undefined ? null : Number(data.y);
    return {
      width: Number.isFinite(width) ? Math.min(4000, Math.max(1024, width)) : fallback.width,
      height: Number.isFinite(height) ? Math.min(3000, Math.max(640, height)) : fallback.height,
      x: Number.isFinite(x) ? x : null,
      y: Number.isFinite(y) ? y : null,
      isMaximized: Boolean(data.isMaximized),
    };
  } catch {
    return fallback;
  }
}

function saveWindowState(window) {
  try {
    const bounds = window.getNormalBounds();
    const file = path.join(app.getPath("userData"), "window-state.json");
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(
      file,
      JSON.stringify({
        width: bounds.width,
        height: bounds.height,
        x: bounds.x,
        y: bounds.y,
        isMaximized: window.isMaximized(),
      }),
    );
  } catch {
    // Window state is best effort and must not block closing the app.
  }
}

function openLogStream() {
  try {
    const dir = app.getPath("logs");
    fs.mkdirSync(dir, { recursive: true });
    logPath = path.join(dir, "desktop.log");
    return fs.createWriteStream(logPath, { flags: "a" });
  } catch {
    return null;
  }
}

function writeLog(prefix, chunk) {
  if (backendLog) {
    backendLog.write(`[${new Date().toISOString()}] ${prefix}${chunk}`);
  }
}

function splashUrl() {
  const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Aegis</title>
<style>
  html, body { height: 100%; margin: 0; }
  body {
    display: grid;
    place-items: center;
    background: #0b1020;
    color: #e8ecf5;
    font-family: Segoe UI, system-ui, -apple-system, sans-serif;
  }
  main { text-align: center; padding: 32px; }
  h1 { margin: 0 0 10px; font-size: 34px; letter-spacing: 0.04em; }
  p { margin: 6px 0; color: #9fb0cc; }
  .bar {
    width: 240px;
    height: 4px;
    margin: 22px auto 0;
    overflow: hidden;
    border-radius: 999px;
    background: #1b2540;
  }
  .bar::after {
    content: "";
    display: block;
    width: 40%;
    height: 100%;
    border-radius: inherit;
    background: #4f8cff;
    animation: slide 1.1s ease-in-out infinite alternate;
  }
  @keyframes slide { from { transform: translateX(0); } to { transform: translateX(150%); } }
</style>
</head>
<body>
<main>
  <h1>AEGIS</h1>
  <p>Starting the local trading server…</p>
  <p>First launch can take a few seconds.</p>
  <div class="bar"></div>
</main>
</body>
</html>`;
  return `data:text/html;charset=utf-8,${encodeURIComponent(html)}`;
}

function findFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      server.close(() => resolve(port));
    });
  });
}

function startBackend(port) {
  const command = app.isPackaged
    ? path.join(process.resourcesPath, "backend", "aegis-backend.exe")
    : "python";
  const args = app.isPackaged
    ? []
    : [path.join(__dirname, "..", "backend", "desktop_entry.py")];
  backendError = null;
  backendStderr = "";
  backendLog = openLogStream();
  backend = spawn(command, args, {
    windowsHide: true,
    env: {
      ...process.env,
      AEGIS_PORT: String(port),
      AEGIS_SAFE_MODE: process.env.AEGIS_SAFE_MODE || "",
    },
  });
  backend.stdout.on("data", (chunk) => {
    process.stdout.write(chunk);
    writeLog("OUT ", chunk);
  });
  backend.stderr.on("data", (chunk) => {
    process.stderr.write(chunk);
    writeLog("ERR ", chunk);
    backendStderr = `${backendStderr}${chunk}`.slice(-500);
  });
  backend.on("error", (error) => {
    backendError = error;
  });
  backend.on("exit", (code, signal) => {
    if (backendError === null) {
      backendError = new Error(
        `Backend exited with code ${code ?? signal ?? "unknown"}.`,
      );
    }
    if (startupComplete && !quitting) {
      dialog.showErrorBox(
        "Aegis backend stopped",
        `The local server stopped unexpectedly.\n\nLog file:\n${logPath || "unavailable"}`,
      );
      app.quit();
    }
  });
}

function waitForBackend(baseUrl, timeoutMs = 120000) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((resolve, reject) => {
    const check = () => {
      if (backendError) {
        reject(backendError);
        return;
      }
      if (backend && backend.exitCode !== null) {
        reject(new Error("Backend stopped before it became ready."));
        return;
      }
      if (Date.now() > deadline) {
        reject(new Error("Backend did not start in time."));
        return;
      }
      const req = http.get(`${baseUrl}/healthz/`, (res) => {
        res.resume();
        if (res.statusCode === 200) {
          resolve();
        } else {
          setTimeout(check, 500);
        }
      });
      req.on("error", () => setTimeout(check, 500));
    };
    check();
  });
}

function createWindow() {
  const state = loadWindowState();
  const options = {
    width: state.width,
    height: state.height,
    minWidth: 1024,
    minHeight: 640,
    title: isSafeMode() ? "Aegis (Safe Mode)" : "Aegis",
    backgroundColor: "#0b1020",
    show: false,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      preload: path.join(__dirname, "preload.js"),
    },
  };
  if (state.x !== null && state.y !== null) {
    options.x = state.x;
    options.y = state.y;
  }
  const window = new BrowserWindow(options);
  if (state.isMaximized) {
    window.maximize();
  }
  window.once("ready-to-show", () => window.show());
  window.on("close", () => saveWindowState(window));
  window.on("closed", () => {
    if (mainWindow === window) mainWindow = null;
  });
  window.webContents.on("will-attach-webview", (event) => event.preventDefault());
  return window;
}

function openFolder(folder) {
  try {
    fs.mkdirSync(folder, { recursive: true });
  } catch {
    // Let shell.openPath report a missing folder.
  }
  shell.openPath(folder).catch(() => undefined);
}

async function checkForUpdates(silent = false) {
  if (updateCheckRunning) return;
  updateCheckRunning = true;
  try {
    await updater.checkForUpdates({
      currentVersion: app.getVersion(),
      envUrl: process.env.AEGIS_UPDATE_URL,
      savedUrl: savedFeedUrl(),
      dialog,
      shell,
      statePath: updateStatePath(),
      downloadDir: updateDownloadDir(),
      silent,
      log: updateLog,
    });
  } finally {
    updateCheckRunning = false;
    setupMenu();
  }
}


function backendCommand() {
  return app.isPackaged
    ? path.join(process.resourcesPath, "backend", "aegis-backend.exe")
    : "python";
}

function backendArgs(extra) {
  if (app.isPackaged) return extra || [];
  return [path.join(__dirname, "..", "backend", "desktop_entry.py")].concat(extra || []);
}

function runMaintenance(args, extraEnv = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(backendCommand(), backendArgs(args), {
      windowsHide: true,
      env: { ...process.env, ...extraEnv },
    });
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (chunk) => {
      stdout += chunk;
    });
    child.stderr.on("data", (chunk) => {
      stderr += chunk;
    });
    child.on("error", reject);
    child.on("exit", (code) => {
      if (code === 0) resolve(stdout.trim());
      else reject(new Error((stderr || stdout).trim() || `Maintenance failed with code ${code}.`));
    });
  });
}

function stopBackend() {
  return new Promise((resolve) => {
    if (!backend) {
      resolve();
      return;
    }
    const child = backend;
    const timer = setTimeout(() => {
      try {
        child.kill("SIGKILL");
      } catch {
        // Ignore.
      }
      backend = null;
      resolve();
    }, 5000);
    child.once("exit", () => {
      clearTimeout(timer);
      backend = null;
      resolve();
    });
    try {
      child.kill();
    } catch {
      clearTimeout(timer);
      backend = null;
      resolve();
    }
  });
}

function setupMenu() {
  const template = [
    {
      label: "File",
      submenu: [
        {
          label: "Open Data Folder",
          click: () => openFolder(dataFolder()),
        },
        {
          label: "Open Logs",
          click: () => openFolder(app.getPath("logs")),
        },
        {
          label: "Export Diagnostics...",
          click: async () => {
            const result = await dialog.showSaveDialog(mainWindow, {
              title: "Export diagnostics",
              defaultPath: path.join(
                dataFolder(),
                `aegis-diagnostics-${new Date().toISOString().replace(/[:.]/g, "-")}.zip`,
              ),
              filters: [{ name: "Zip archive", extensions: ["zip"] }],
            });
            if (result.canceled || !result.filePath) return;
            try {
              await runMaintenance(["--aegis-diagnostics", result.filePath], {
                AEGIS_LOG_DIR: app.getPath("logs"),
              });
              dialog.showMessageBox(mainWindow, {
                type: "info",
                title: "Diagnostics exported",
                message: "The diagnostics file was written.",
                detail: result.filePath,
              });
            } catch (error) {
              dialog.showErrorBox("Diagnostics failed", error.message);
            }
          },
        },
        { type: "separator" },
        {
          label: "Back Up Database...",
          click: async () => {
            const result = await dialog.showSaveDialog(mainWindow, {
              title: "Back up database",
              defaultPath: path.join(
                dataFolder(),
                `aegis-backup-${new Date().toISOString().replace(/[:.]/g, "-")}.sqlite3`,
              ),
              filters: [{ name: "SQLite database", extensions: ["sqlite3", "db"] }],
            });
            if (result.canceled || !result.filePath) return;
            try {
              await runMaintenance(["--aegis-backup", result.filePath]);
              dialog.showMessageBox(mainWindow, {
                type: "info",
                title: "Backup complete",
                message: "The database was backed up.",
                detail: result.filePath,
              });
            } catch (error) {
              dialog.showErrorBox("Backup failed", error.message);
            }
          },
        },
        {
          label: "Restore Database...",
          click: async () => {
            const picked = await dialog.showOpenDialog(mainWindow, {
              title: "Restore database",
              properties: ["openFile"],
              filters: [{ name: "SQLite database", extensions: ["sqlite3", "db"] }],
            });
            if (picked.canceled || !picked.filePaths || !picked.filePaths.length) return;
            const source = picked.filePaths[0];
            const confirm = await dialog.showMessageBox(mainWindow, {
              type: "warning",
              buttons: ["Restore", "Cancel"],
              defaultId: 1,
              cancelId: 1,
              title: "Restore database",
              message: "Replace the current database with the selected backup?",
              detail:
                "Aegis will restart. The current database is saved as a .pre-restore file.",
            });
            if (confirm.response !== 0) return;
            try {
              await stopBackend();
              await runMaintenance(["--aegis-restore", source]);
              startBackend(backendPort);
              await waitForBackend(baseUrl);
              if (mainWindow && !mainWindow.isDestroyed()) {
                mainWindow.loadURL(baseUrl).catch(() => undefined);
              }
              dialog.showMessageBox(mainWindow, {
                type: "info",
                title: "Restore complete",
                message: "The database was restored.",
                detail: source,
              });
            } catch (error) {
              try {
                startBackend(backendPort);
                await waitForBackend(baseUrl);
                if (mainWindow && !mainWindow.isDestroyed()) {
                  mainWindow.loadURL(baseUrl).catch(() => undefined);
                }
              } catch {
                // Leave the error dialog to explain the failure.
              }
              dialog.showErrorBox("Restore failed", error.message);
            }
          },
        },
        { type: "separator" },
        {
          label: isSafeMode() ? "Restart Normally" : "Restart in Safe Mode",
          click: () => restartWithSafeMode(!isSafeMode()),
        },
        { type: "separator" },
        { role: "quit" },
      ],
    },
    {
      label: "Edit",
      submenu: [
        { role: "undo" },
        { role: "redo" },
        { type: "separator" },
        { role: "cut" },
        { role: "copy" },
        { role: "paste" },
        { role: "selectAll" },
      ],
    },
    {
      label: "View",
      submenu: [
        { role: "reload" },
        { role: "forceReload" },
        { role: "toggleDevTools" },
        { type: "separator" },
        { role: "resetZoom" },
        { role: "zoomIn" },
        { role: "zoomOut" },
        { type: "separator" },
        { role: "togglefullscreen" },
      ],
    },
    {
      label: "Help",
      submenu: [
        { label: updateStatusLabel(), enabled: false },
        { label: updateFeedLabel(), enabled: false },
        { type: "separator" },
        {
          label: "Check for Updates",
          click: () => checkForUpdates(),
        },
        {
          label: "Roll Back Update",
          click: () => rollbackUpdate(),
        },
        {
          label: "Set Update Feed URL...",
          click: () => showFeedSettingsWindow(),
        },
        { type: "separator" },
        {
          label: "About Aegis",
          click: () => {
            dialog.showMessageBox({
              type: "info",
              title: "About Aegis",
              message: "Aegis",
              detail: `Version ${app.getVersion()}\nLocal trading workstation\nData folder: ${dataFolder()}`,
            });
          },
        },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function attachNavigationRules(window, origin) {
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) {
      shell.openExternal(url).catch(() => undefined);
    }
    return { action: "deny" };
  });
  window.webContents.on("will-navigate", (event, url) => {
    try {
      if (new URL(url).origin === origin) return;
    } catch {
      // Invalid URL: block it below.
    }
    event.preventDefault();
    if (/^https?:\/\//i.test(url)) {
      shell.openExternal(url).catch(() => undefined);
    }
  });
}

async function main() {
  setupMenu();
  mainWindow = createWindow();
  mainWindow.loadURL(splashUrl()).catch(() => undefined);

  try {
    const port = await findFreePort();
    backendPort = port;
    baseUrl = `http://127.0.0.1:${port}`;
    startBackend(port);
    await waitForBackend(baseUrl);
  } catch (error) {
    const detail = backendStderr.trim();
    dialog.showErrorBox(
      "Aegis could not start",
      detail
        ? `${error.message}\n\n${detail}\n\nLog file:\n${logPath || "unavailable"}`
        : `${error.message}\n\nLog file:\n${logPath || "unavailable"}`,
    );
    if (mainWindow && !mainWindow.isDestroyed()) mainWindow.destroy();
    app.quit();
    return;
  }

  if (!mainWindow || mainWindow.isDestroyed()) {
    app.quit();
    return;
  }
  startupComplete = true;
  if (!isSafeMode()) {
    setTimeout(() => checkForUpdates(true), 10000);
  }
  attachNavigationRules(mainWindow, new URL(baseUrl).origin);
  mainWindow.loadURL(baseUrl).catch((error) => {
    dialog.showErrorBox("Aegis could not open", error.message);
    app.quit();
  });
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.show();
    mainWindow.focus();
  });
  app.whenReady().then(main);
  app.on("window-all-closed", () => app.quit());
  app.on("before-quit", () => {
    quitting = true;
    if (backend) {
      backend.kill();
      backend = null;
    }
    if (backendLog) {
      backendLog.end();
      backendLog = null;
    }
  });
}
