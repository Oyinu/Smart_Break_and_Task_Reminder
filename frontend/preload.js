const { contextBridge, ipcRenderer } = require('electron');

// This is the only thing the UI (renderer.js / index.html) is allowed to
// call. It cannot touch the filesystem or the database directly - it can
// only ask the main process for a snapshot.
contextBridge.exposeInMainWorld('dashboardAPI', {
  getSnapshot: () => ipcRenderer.invoke('get-dashboard-snapshot'),
});
