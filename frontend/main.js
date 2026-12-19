const { app, BrowserWindow, ipcMain } = require('electron');
const path = require('path');
const fs = require('fs');

// data/ lives one level up from this frontend folder, as a sibling of the
// Python scripts.
const DATA_DIR = path.join(__dirname, '..', 'data');
const DASHBOARD_PATH = path.join(DATA_DIR, 'dashboard.json');
const PENDING_TASKS_DIR = path.join(DATA_DIR, 'pending_tasks');

function createWindow() {
  const win = new BrowserWindow({
    width: 900,
    height: 650,
    title: 'Smart Break and Task Reminder System',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  win.loadFile('index.html');

  // Windows quirk: after another window (e.g. a toast notification) takes
  // focus, Electron can come back with the window focused but the page not
  // accepting keyboard input. Re-focus the page whenever the window regains
  // focus.
  win.on('focus', () => win.webContents.focus());
}

// The renderer (UI) can never read files directly - it asks the main
// process for the latest snapshot through this handler, and preload.js
// is the only bridge between the two.
ipcMain.handle('get-dashboard-snapshot', () => {
  try {
    const raw = fs.readFileSync(DASHBOARD_PATH, 'utf-8');
    return { ok: true, data: JSON.parse(raw) };
  } catch (err) {
    // Most common cause: main.py hasn't written its first snapshot yet,
    // or isn't running at all. Not a crash - just means "no data yet".
    return { ok: false, error: err.message };
  }
});

// Creating a task does not touch SQLite directly from here (that would
// need a native Node SQLite module). Instead we drop a small JSON request
// file into data/pending_tasks/, and main.py's background watcher picks it
// up, creates the task through the normal task_manager.add_task() path
// (so it gets scheduled correctly), and deletes the request file.
ipcMain.handle('create-task', (event, payload) => {
  try {
    if (!payload || !payload.title || !payload.due_time) {
      return { ok: false, error: 'Title and due time are required.' };
    }
    fs.mkdirSync(PENDING_TASKS_DIR, { recursive: true });

    const safeTitle = String(payload.title).slice(0, 40).replace(/[^a-z0-9]+/gi, '_');
    const fname = `task_${Date.now()}_${safeTitle}.json`;
    const fpath = path.join(PENDING_TASKS_DIR, fname);

    const request = {
      title: payload.title,
      category: payload.category || '',
      due_time: payload.due_time,
      recurrence: payload.recurrence || 'none',
    };

    fs.writeFileSync(fpath, JSON.stringify(request));
    return { ok: true };
  } catch (err) {
    return { ok: false, error: err.message };
  }
});

// Complete / delete a task: same file-drop mechanism as create-task, with
// an "action" field that main.py's pending-task watcher understands.
ipcMain.handle('task-action', (event, payload) => {
  try {
    if (!payload || !['complete', 'delete'].includes(payload.action) || !Number.isInteger(payload.id)) {
      return { ok: false, error: 'Invalid task action.' };
    }
    fs.mkdirSync(PENDING_TASKS_DIR, { recursive: true });
    const fname = `action_${Date.now()}_${payload.action}_${payload.id}.json`;
    fs.writeFileSync(
      path.join(PENDING_TASKS_DIR, fname),
      JSON.stringify({ action: payload.action, id: payload.id })
    );
    return { ok: true };
  } catch (err) {
    return { ok: false, error: err.message };
  }
});

app.whenReady().then(() => {
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
