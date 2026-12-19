const POLL_INTERVAL_MS = 2000;

const scoreEl = document.getElementById('score-value');
const thresholdEl = document.getElementById('threshold-value');
const pendingEl = document.getElementById('pending-count');
const statusDot = document.getElementById('status-dot');
const connStatus = document.getElementById('conn-status');
const taskBody = document.getElementById('task-body');
const taskEmpty = document.getElementById('task-empty');

let chart = null;

function setLive(isLive, message) {
  statusDot.className = 'status-dot ' + (isLive ? 'status-live' : 'status-stale');
  connStatus.textContent = '';
  connStatus.appendChild(statusDot);
  connStatus.appendChild(document.createTextNode(message));
}

function renderChart(history) {
  const labels = history.map((h) => {
    const d = new Date(h.timestamp);
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  });
  const scores = history.map((h) => h.score);

  if (!chart) {
    const ctx = document.getElementById('fatigue-chart').getContext('2d');
    chart = new Chart(ctx, {
      type: 'line',
      data: {
        labels,
        datasets: [{
          label: 'Fatigue score',
          data: scores,
          borderColor: '#1565c0',
          backgroundColor: 'rgba(21, 101, 192, 0.1)',
          tension: 0.3,
          fill: true,
          pointRadius: 0,
        }],
      },
      options: {
        animation: false,
        responsive: true,
        scales: {
          y: { min: 0, max: 100 },
        },
        plugins: { legend: { display: false } },
      },
    });
  } else {
    chart.data.labels = labels;
    chart.data.datasets[0].data = scores;
    chart.update('none');
  }
}

function renderTasks(tasks) {
  taskBody.innerHTML = '';
  if (!tasks || tasks.length === 0) {
    taskEmpty.style.display = 'block';
    return;
  }
  taskEmpty.style.display = 'none';

  tasks.forEach((t) => {
    const tr = document.createElement('tr');
    if (t.is_completed) tr.classList.add('done');
    tr.innerHTML = `
      <td>${escapeHtml(t.title)}</td>
      <td>${escapeHtml(t.category || '-')}</td>
      <td>${formatDue(t.due_time)}</td>
      <td>${escapeHtml(t.recurrence)}</td>
      <td>${t.is_completed ? 'Done' : 'Pending'}</td>
      <td>
        ${t.is_completed ? '' : `<button class="row-btn" data-action="complete" data-id="${t.id}">Done</button>`}
        <button class="row-btn danger" data-action="delete" data-id="${t.id}">Delete</button>
      </td>
    `;
    taskBody.appendChild(tr);
  });
}

function formatDue(iso) {
  try {
    const d = new Date(iso);
    return d.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  } catch {
    return iso;
  }
}

function escapeHtml(str) {
  const div = document.createElement('div');
  div.textContent = str == null ? '' : String(str);
  return div.innerHTML;
}

async function refresh() {
  const result = await window.dashboardAPI.getSnapshot();

  if (!result.ok) {
    setLive(false, 'no data yet — is main.py running?');
    return;
  }

  const snapshot = result.data;

  const score = snapshot.fatigue_score ?? 0;
  scoreEl.textContent = score.toFixed(1);
  scoreEl.className = score >= (snapshot.fatigue_threshold || 70) ? 'value warn' : 'value ok';
  thresholdEl.textContent = snapshot.fatigue_threshold ?? '--';

  const pending = (snapshot.tasks || []).filter((t) => !t.is_completed).length;
  pendingEl.textContent = pending;

  renderChart(snapshot.history || []);
  renderTasks(snapshot.tasks || []);

  setLive(true, `live — updated ${new Date(snapshot.updated_at).toLocaleTimeString()}`);
}

refresh();
setInterval(refresh, POLL_INTERVAL_MS);

// ---- Add Task form ----
// Prefill the Due field with "2 minutes from now" (local time) so a quick
// test task only needs a title.
function defaultDue() {
  const d = new Date(Date.now() + 2 * 60 * 1000);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
document.getElementById('f-due').value = defaultDue();
const taskForm = document.getElementById('task-form');
const formStatus = document.getElementById('form-status');
const submitBtn = document.getElementById('f-submit');

taskForm.addEventListener('submit', async (e) => {
  e.preventDefault();

  const title = document.getElementById('f-title').value.trim();
  const category = document.getElementById('f-category').value.trim();
  const due = document.getElementById('f-due').value; // e.g. "2026-12-05T10:00"
  const recurrence = document.getElementById('f-recurrence').value;

  if (!title || !due) {
    formStatus.textContent = 'Title and due time are required.';
    formStatus.className = 'error';
    return;
  }

  submitBtn.disabled = true;
  formStatus.textContent = 'Queuing task...';
  formStatus.className = '';

  let result;
  try {
    if (typeof window.dashboardAPI.createTask !== 'function') {
      throw new Error('createTask missing - fully close the app and run npm start again');
    }
    result = await Promise.race([
      window.dashboardAPI.createTask({ title, category, due_time: due, recurrence }),
      new Promise((_, reject) => setTimeout(() => reject(new Error('no reply from main process (timed out)')), 5000)),
    ]);
  } catch (err) {
    result = { ok: false, error: err.message };
  }

  submitBtn.disabled = false;

  if (result.ok) {
    formStatus.textContent = 'Task queued — it will appear below in a few seconds.';
    formStatus.className = 'success';
    taskForm.reset();
    document.getElementById('f-due').value = defaultDue();
  } else {
    formStatus.textContent = 'Failed: ' + result.error;
    formStatus.className = 'error';
  }
});

// ---- Complete / Delete buttons (event delegation on the table body) ----
taskBody.addEventListener('click', async (e) => {
  const btn = e.target.closest('button[data-action]');
  if (!btn) return;
  btn.disabled = true;
  const result = await window.dashboardAPI.taskAction({
    action: btn.dataset.action,
    id: Number(btn.dataset.id),
  });
  if (!result.ok) {
    btn.disabled = false;
    alert('Could not do that: ' + result.error);
  }
});
