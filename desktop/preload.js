"use strict";

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("aegisUpdate", {
  save: (url) => ipcRenderer.invoke("update-feed:save", url),
  close: () => ipcRenderer.invoke("update-feed:close"),
});

contextBridge.exposeInMainWorld("aegisDesktop", {
  notify: (title, body) => ipcRenderer.invoke("desktop:notify", { title, body }),
  isDesktop: true,
});
