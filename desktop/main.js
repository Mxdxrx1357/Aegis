const { app, BrowserWindow, dialog } = require("electron");
const { spawn } = require("child_process");
const http = require("http");
const path = require("path");

const BASE_URL = "http://127.0.0.1:8000";
let backend = null;

function startBackend() {
  const command = app.isPackaged
    ? path.join(process.resourcesPath, "backend", "aegis-backend.exe")
    : "python";
  const args = app.isPackaged
    ? []
    : [path.join(__dirname, "..", "backend", "desktop_entry.py")];
  backend = spawn(command, args, { windowsHide: true });
  backend.stdout.pipe(process.stdout);
  backend.stderr.pipe(process.stderr);
}

function waitForBackend(timeoutMs = 120000) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((resolve, reject) => {
    const check = () => {
      if (backend.exitCode !== null) {
        reject(new Error("Backend stopped before it became ready."));
        return;
      }
      if (Date.now() > deadline) {
        reject(new Error("Backend did not start in time."));
        return;
      }
      const req = http.get(`${BASE_URL}/healthz/`, (res) => {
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

async function main() {
  startBackend();
  try {
    await waitForBackend();
  } catch (error) {
    dialog.showErrorBox("Aegis could not start", error.message);
    app.quit();
    return;
  }
  const window = new BrowserWindow({
    width: 1280,
    height: 800,
    webPreferences: { contextIsolation: true },
  });
  window.loadURL(BASE_URL);
}

app.whenReady().then(main);
app.on("before-quit", () => {
  if (backend) {
    backend.kill();
    backend = null;
  }
});
