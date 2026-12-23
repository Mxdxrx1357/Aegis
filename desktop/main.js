const { app, BrowserWindow } = require("electron");

function createWindow() {
  const win = new BrowserWindow({
    width: 1280,
    height: 800,
    webPreferences: { contextIsolation: true },
  });
  win.loadURL(process.env.AEGIS_URL || "http://127.0.0.1:3000");
}

app.whenReady().then(createWindow);
app.on("window-all-closed", () => app.quit());
