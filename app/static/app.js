const tokenInput = document.getElementById('token');
const saveTokenBtn = document.getElementById('saveToken');
const interestsEl = document.getElementById('interests');
const excludeEl = document.getElementById('exclude');
const saveProfileBtn = document.getElementById('saveProfile');
const profileStatus = document.getElementById('profileStatus');
const runNowBtn = document.getElementById('runNow');
const refreshBtn = document.getElementById('refresh');
const datePick = document.getElementById('datePick');
const summaryEl = document.getElementById('summary');
const articlesEl = document.getElementById('articles');
const metaEl = document.getElementById('meta');
const historyEl = document.getElementById('history');

function getToken() { return localStorage.getItem('app_token') || ''; }
function setToken(t) { localStorage.setItem('app_token', t); }
function headers() {
  const h = { 'Content-Type': 'application/json' };
  const t = getToken();
  if (t) h['X-App-Token'] = t;
  return h;
}

async function api(path, opts = {}) {
  const res = await fetch(path, { ...opts, headers: { ...(opts.headers || {}), ...headers() } });
  const text = await res.text();
  let data;
  try { data = JSON.parse(text); } catch { data = { raw: text }; }
  if (!res.ok) throw new Error(data.detail || data.error || ('Request failed: ' + res.status));
  return data;
}

function todayStr() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function escapeHtml(s) { return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
function escapeAttr(s) { return escapeHtml(s).replace(/'/g, '&#39;'); }

function renderDigest(d) {
  if (!d) { summaryEl.textContent = 'No digest for this day.'; articlesEl.innerHTML = ''; metaEl.textContent = ''; return; }
  summaryEl.textContent = d.summary || '(no summary)';
  const bits = [`Date: ${d.date}`, `Status: ${d.status}`, `Scanned: ${d.raw_count}`, `Selected: ${d.selected_count}`];
  if (d.model_used) bits.push(`Model: ${d.model_used}`);
  if (d.error) bits.push(`Error: ${d.error}`);
  metaEl.innerHTML = bits.map(b => `<span>${escapeHtml(b)}</span>`).join(' · ');
  const items = d.articles || [];
  if (!items.length) { articlesEl.innerHTML = '<div class="status">No relevant articles.</div>'; return; }
  articlesEl.innerHTML = items.map(a => `
    <div class="article">
      <a href="${escapeAttr(a.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(a.title || a.url)}</a>
      <div class="meta-line">${escapeHtml([a.source, a.provider, a.published_at].filter(Boolean).join(' · '))}</div>
      ${a.why_relevant ? `<div class="why">${escapeHtml(a.why_relevant)}</div>` : ''}
    </div>
  `).join('');
}

async function loadProfile() {
  try {
    const p = await api('/api/profile');
    interestsEl.value = p.interests || '';
    excludeEl.value = p.exclude || '';
    profileStatus.textContent = 'Profile loaded.';
  } catch (e) {
    profileStatus.textContent = 'Could not load profile: ' + e.message;
  }
}

async function saveProfile() {
  saveProfileBtn.disabled = true;
  profileStatus.textContent = 'Saving...';
  try {
    await api('/api/profile', { method: 'PUT', body: JSON.stringify({ interests: interestsEl.value, exclude: excludeEl.value }) });
    profileStatus.textContent = 'Saved.';
  } catch (e) {
    profileStatus.textContent = 'Save failed: ' + e.message;
  } finally { saveProfileBtn.disabled = false; }
}

async function loadHistory() {
  try {
    const list = await api('/api/digests');
    if (!list.length) { historyEl.innerHTML = '<span class="status">No digests yet.</span>'; return; }
    historyEl.innerHTML = list.map(d => `
      <button class="pill ${d.status === 'error' ? 'error' : ''} ${d.date === datePick.value ? 'active' : ''}" data-date="${escapeAttr(d.date)}">
        ${escapeHtml(d.date)}${d.status === 'error' ? ' (!)' : ''}
      </button>
    `).join('');
    historyEl.querySelectorAll('.pill').forEach(btn => btn.addEventListener('click', () => {
      datePick.value = btn.dataset.date;
      loadDigestByDate(btn.dataset.date);
      loadHistory();
    }));
  } catch (e) {
    historyEl.innerHTML = `<span class="error-text">Could not load history: ${escapeHtml(e.message)}</span>`;
  }
}

async function loadDigestByDate(day) {
  metaEl.textContent = 'Loading...';
  try {
    const d = await api('/api/digests/' + encodeURIComponent(day));
    renderDigest(d);
  } catch (e) {
    summaryEl.textContent = 'No digest for this day. (' + e.message + ')';
    articlesEl.innerHTML = '';
    metaEl.textContent = '';
  }
}

async function runNow() {
  runNowBtn.disabled = true;
  metaEl.textContent = 'Running... fetching and summarizing news (can take up to a minute).';
  try {
    const d = await api('/api/run?force=1', { method: 'POST' });
    datePick.value = d.date;
    renderDigest(d);
    await loadHistory();
  } catch (e) {
    metaEl.innerHTML = `<span class="error-text">Run failed: ${escapeHtml(e.message)}</span>`;
  } finally { runNowBtn.disabled = false; }
}

saveTokenBtn.addEventListener('click', () => {
  setToken(tokenInput.value.trim());
  profileStatus.textContent = 'Token saved locally.';
  loadProfile();
  loadHistory();
});
saveProfileBtn.addEventListener('click', saveProfile);
runNowBtn.addEventListener('click', runNow);
refreshBtn.addEventListener('click', () => { loadDigestByDate(datePick.value); loadHistory(); });
datePick.addEventListener('change', () => { loadDigestByDate(datePick.value); loadHistory(); });

tokenInput.value = getToken();
datePick.value = todayStr();
loadProfile().then(() => { loadHistory(); loadDigestByDate(datePick.value); });
