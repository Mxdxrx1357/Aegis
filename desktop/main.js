const { app, BrowserWindow, dialog, Menu, shell } = require("electron");
const { spawn } = require("child_process");
const fs = require("fs");
const http = require("http");
const net = require("net");
const path = require("path");

let mainWindow = null;
let backend = null;
let backendError = null;
let backendStderr = "";
let backendLog = null;
let logPath = "";
let baseUrl = "";
let quitting = false;
let startupComplete = false;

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
    env: { ...process.env, AEGIS_PORT: String(port) },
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
    title: "Aegis",
    backgroundColor: "#0b1020",
    show: false,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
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
