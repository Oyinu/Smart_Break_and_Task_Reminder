const { contextBridge, ipcRenderer } = require('electron');

// This is the only thing the UI (renderer.js / index.html) is allowed to
// call. It cannot touch the filesystem or the database directly - it can
// only ask the main process for a snapshot, or ask it to queue a new task.
contextBridge.exposeInMainWorld('dashboardAPI', {
  getSnapshot: () => ipcRenderer.invoke('get-dashboard-snapshot'),
  createTask: (payload) => ipcRenderer.invoke('create-task', payload),
  taskAction: (payload) => ipcRenderer.invoke('task-action', payload),
});
