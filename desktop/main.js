const { app, BrowserWindow } = require("electron");
const { spawn } = require("child_process");
const http = require("http");
const path = require("path");

let backend = null;
let mainWindow = null;

function backendCommand() {
  if (app.isPackaged) {
    return { cmd: path.join(process.resourcesPath, "backend", "aegis-backend.exe"), args: [], cwd: undefined };
  }
  const python = process.env.AEGIS_PYTHON || "python";
  return {
    cmd: python,
    args: [path.join(__dirname, "..", "backend", "desktop_entry.py")],
    cwd: path.join(__dirname, "..", "backend"),
  };
}

function startBackend() {
  const { cmd, args, cwd } = backendCommand();
  backend = spawn(cmd, args, { cwd, windowsHide: true, env: process.env });
  backend.stdout.on("data", (d) => process.stdout.write(d));
  backend.stderr.on("data", (d) => process.stderr.write(d));
  backend.on("exit", (code) => {
    if (code !== 0 && code !== null) {
      console.error("Backend exited with code", code);
    }
  });
}

function waitForBackend(timeoutMs = 120000) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((resolve, reject) => {
    const attempt = () => {
      if (Date.now() > deadline) {
        reject(new Error("Backend did not start in time"));
        return;
      }
      const req = http.get("http://127.0.0.1:8000/healthz/", (res) => {
        if (res.statusCode === 200) {
          resolve();
        } else {
          setTimeout(attempt, 500);
        }
        res.resume();
      });
      req.on("error", () => setTimeout(attempt, 500));
    };
    attempt();
  });
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    webPreferences: { contextIsolation: true },
  });
  mainWindow.loadURL("http://127.0.0.1:8000");
  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

app.whenReady().then(async () => {
  startBackend();
  try {
    await waitForBackend();
  } catch (err) {
    console.error(err);
  }
  createWindow();
});

app.on("window-all-closed", () => {
  if (backend) {
    backend.kill();
    backend = null;
  }
  app.quit();
});

app.on("before-quit", () => {
  if (backend) {
    backend.kill();
    backend = null;
  }
});