const { app, BrowserWindow, dialog } = require("electron");
const { spawn } = require("child_process");
const http = require("http");
const net = require("net");
const path = require("path");

let backend = null;
let backendError = null;
let backendStderr = "";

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
  backend = spawn(command, args, {
    windowsHide: true,
    env: { ...process.env, AEGIS_PORT: String(port) },
  });
  backend.stdout.pipe(process.stdout);
  backend.stderr.on("data", (chunk) => {
    process.stderr.write(chunk);
    backendStderr = `${backendStderr}${chunk}`.slice(-500);
  });
  backend.on("error", (error) => {
    backendError = error;
  });
  backend.on("exit", (code) => {
    if (backendError === null) {
      backendError = new Error(`Backend exited with code ${code}.`);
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
      if (backend.exitCode !== null) {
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

async function main() {
  let baseUrl;
  try {
    const port = await findFreePort();
    baseUrl = `http://127.0.0.1:${port}`;
    startBackend(port);
    await waitForBackend(baseUrl);
  } catch (error) {
    const detail = backendStderr.trim();
    dialog.showErrorBox(
      "Aegis could not start",
      detail ? `${error.message}\n\n${detail}` : error.message,
    );
    app.quit();
    return;
  }
  const window = new BrowserWindow({
    width: 1280,
    height: 800,
    webPreferences: { contextIsolation: true },
  });
  window.loadURL(baseUrl);
}

app.whenReady().then(main);
app.on("before-quit", () => {
  if (backend) {
    backend.kill();
    backend = null;
  }
});
