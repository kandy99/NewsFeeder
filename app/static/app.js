const tokenInput = document.getElementById('token');
const saveTokenBtn = document.getElementById('saveToken');
const tokenBox = document.getElementById('tokenBox');
const tokenSummary = document.getElementById('tokenSummary');
const modeNote = document.getElementById('modeNote');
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
const profileCard = document.querySelector('.profile-card');
const jobStateEl = document.getElementById('jobState');

function getToken() { return localStorage.getItem('app_token') || ''; }
function setToken(t) { localStorage.setItem('app_token', t); }
function hasToken() { return getToken().length > 0; }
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

/* Visitors read the same digest. Only the owner (token) can run it or edit. */
function applyMode() {
  const owner = hasToken();
  // Visitors get no run or refresh controls: they only read the daily digest.
  runNowBtn.hidden = !owner;
  refreshBtn.hidden = !owner;
  runNowBtn.disabled = !owner;
  saveProfileBtn.disabled = !owner;
  interestsEl.readOnly = !owner;
  excludeEl.readOnly = !owner;
  tokenSummary.textContent = owner ? 'Owner: signed in' : 'Owner sign-in';
  // the interest profile is for the owner only
  profileCard.hidden = !owner;
  if (!owner) {
    modeNote.hidden = false;
    modeNote.textContent = 'Read-only view. Everyone sees the same digest for the day. To run it again or change the profile, open “Owner sign-in” and paste your app token.';
  } else {
    modeNote.hidden = true;
    modeNote.textContent = '';
  }
}

/* One bullet per story, numbered, with its source as the link. */
function renderDigest(d) {
  if (!d) {
    summaryEl.textContent = 'No digest for this day.';
    articlesEl.innerHTML = '';
    metaEl.textContent = '';
    return;
  }
  if (typeof d !== 'object' || Array.isArray(d) || !('status' in d) || !('summary' in d)) {
    summaryEl.textContent = 'Could not read the digest. Reload the page to try again.';
    articlesEl.innerHTML = '';
    metaEl.textContent = '';
    return;
  }
  if (d.status === 'running') {
    summaryEl.textContent = 'A digest is being prepared. This can take a few minutes.';
    articlesEl.innerHTML = '<div class="status">The stories will appear here when the run finishes.</div>';
    metaEl.textContent = 'Status: running';
    return;
  }
  if (d.status === 'interrupted') {
    summaryEl.textContent = hasToken()
      ? 'The previous run was interrupted before it finished. Click Run now to retry.'
      : 'The last run did not finish. A new digest will be ready on the next daily run.';
    articlesEl.innerHTML = '';
    metaEl.textContent = 'Status: interrupted';
    return;
  }
  summaryEl.textContent = d.summary || '(no summary)';
  const bits = [`Status: ${d.status}`, `Scanned: ${d.raw_count}`, `Selected: ${d.selected_count}`];
  if (d.error) bits.push(`Error: ${d.error}`);
  metaEl.innerHTML = bits.map(b => `<span>${escapeHtml(b)}</span>`).join('');

  const items = d.articles || [];
  if (!items.length) {
    articlesEl.innerHTML = '<div class="status">No relevant articles.</div>';
    return;
  }
  articlesEl.innerHTML = `<ol class="stories">${items.map(a => {
    const meta = [a.source, a.published_at].filter(Boolean).join(' · ');
    const score = (a.importance || a.confidence)
      ? `<div class="score">Importance ${a.importance ?? '-'}/5 · Confidence ${a.confidence ?? '-'}%</div>`
      : '';
    const link = escapeAttr(a.url || '');
    const label = escapeHtml(a.title || a.url || 'Untitled');
    const names = Array.isArray(a.also_sources) ? a.also_sources.filter(Boolean) : [];
    const also = Number(a.also_covered || 0) || names.length;
    let coverage = '';
    if (also > 0) {
      const shown = names.slice(0, 3).map(escapeHtml).join(', ');
      const extra = names.length > 3 ? ` +${names.length - 3} more` : '';
      coverage = `<div class="also">Also covered by ${also} more article${also === 1 ? '' : 's'}${shown ? ': ' + shown + extra : ''}</div>`;
    }
    return `<li class="story">
      ${score}
      ${a.why_relevant ? `<div class="why">${escapeHtml(a.why_relevant)}</div>` : ''}
      <a class="cite" href="${link}" target="_blank" rel="noopener noreferrer">${label}</a>
      ${meta ? `<div class="meta-line">${escapeHtml(meta)}</div>` : ''}
      ${coverage}
    </li>`;
  }).join('')}</ol>`;
}

function tokenProblem(message) {
  const text = String(message || '').toLowerCase();
  if (text.includes('unauthorized') || text.includes('401')) {
    profileStatus.innerHTML = '<span class="error-text">That token is wrong. Open “Owner sign-in” and paste the correct app token.</span>';
    tokenInput.classList.add('needs-token');
    return true;
  }
  return false;
}

function clearTokenProblem() { tokenInput.classList.remove('needs-token'); }

async function loadProfile() {
  try {
    const p = await api('/api/profile');
    interestsEl.value = p.interests || '';
    excludeEl.value = p.exclude || '';
    profileStatus.textContent = '';
  } catch (e) {
    profileStatus.textContent = 'Could not load profile: ' + e.message;
  }
}

async function saveProfile() {
  if (!hasToken()) { applyMode(); return; }
  saveProfileBtn.disabled = true;
  profileStatus.textContent = 'Saving...';
  try {
    await api('/api/profile', { method: 'PUT', body: JSON.stringify({ interests: interestsEl.value, exclude: excludeEl.value }) });
    profileStatus.textContent = 'Saved.';
  } catch (e) {
    if (!tokenProblem(e.message)) profileStatus.textContent = 'Save failed: ' + e.message;
  } finally { saveProfileBtn.disabled = !hasToken(); }
}

async function loadHistory() {
  try {
    const list = await api('/api/digests');
    if (!list.length) { historyEl.innerHTML = '<span class="status">No digests yet.</span>'; return; }
    historyEl.innerHTML = list.map(d => {
      const bad = d.status === 'error' || d.status === 'interrupted';
      const note = d.status === 'error' ? ' (!)'
        : d.status === 'interrupted' ? ' (interrupted)'
        : d.status === 'running' ? ' (running)' : '';
      return `
      <button class="pill ${bad ? 'error' : ''} ${d.status === 'running' ? 'running' : ''} ${d.date === datePick.value ? 'active' : ''}" data-date="${escapeAttr(d.date)}">
        ${escapeHtml(d.date)}${note}
      </button>
    `;
    }).join('');
    historyEl.querySelectorAll('.pill').forEach(btn => btn.addEventListener('click', () => {
      datePick.value = btn.dataset.date;
      loadDigestByDate(btn.dataset.date);
      loadHistory();
    }));
  } catch (e) {
    historyEl.innerHTML = `<span class="error-text">Could not load history: ${escapeHtml(e.message)}</span>`;
  }
}

async function newestSavedDay() {
  // The day key is made on the server in its own timezone, so the reader's
  // "today" can be one day ahead. Fall back to the newest saved digest.
  try {
    const list = await api('/api/digests');
    return list && list.length ? list[0].date : null;
  } catch { return null; }
}

async function loadDigestByDate(day) {
  // An empty date field used to request /api/digests/ (the whole list) and
  // render it as one digest, which showed "Status: undefined".
  if (!day) { day = todayStr(); datePick.value = day; }
  metaEl.textContent = 'Loading...';
  try {
    const d = await api('/api/digests/' + encodeURIComponent(day));
    renderDigest(d);
  } catch (e) {
    if (String(e.message).includes('404') || /not found/i.test(e.message)) {
      const newest = await newestSavedDay();
      if (newest && newest !== day) {
        datePick.value = newest;
        await loadDigestByDate(newest);
        summaryEl.textContent = 'No digest for ' + day + ' yet. Showing the newest one, ' + newest + '.';
        return;
      }
      summaryEl.textContent = 'No digest for this day yet.';
      articlesEl.innerHTML = '';
      metaEl.textContent = '';
      return;
    }
    summaryEl.textContent = 'Could not load this day. (' + e.message + ')';
    articlesEl.innerHTML = '';
    metaEl.textContent = '';
  }
}

let pollTimer = null;

function stopPolling() {
  if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
}

function sleep(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }

async function pollJob(day) {
  stopPolling();
  runNowBtn.disabled = true;
  const started = Date.now();
  let failures = 0;
  while (true) {
    let state;
    try {
      state = await api('/api/jobs/status');
      failures = 0;
    } catch (e) {
      if (tokenProblem(e.message)) throw e;
      failures += 1;
      if (failures >= 4) throw new Error('could not reach the server while the digest was running');
    }
    if (state && !state.running) {
      let failure = '';
      if (state.status === 'error') failure = state.error || 'the digest job stopped';
      // A fresh server process starts at "idle". If the job was running when
      // we began polling, idle means the deploy or restart killed it.
      else if (state.status === 'idle') failure = 'the server restarted before the run finished';
      const finishedDay = state.date || day || datePick.value;
      if (finishedDay) datePick.value = finishedDay;
      await loadDigestByDate(finishedDay);
      await loadHistory();
      // loadDigestByDate rewrites the status line, so re-add the failure last.
      if (failure) {
        const prefix = metaEl.innerHTML ? metaEl.innerHTML + ' ' : '';
        metaEl.innerHTML = prefix + `<span class="error-text">Run failed: ${escapeHtml(failure)}</span>`;
      }
      return state;
    }
    const secs = Math.round((Date.now() - started) / 1000);
    metaEl.textContent = `Running... ${secs}s. Fetching and summarizing news; this can take a few minutes.`;
    await sleep(3000);
  }
}

async function runNow() {
  if (!hasToken()) { applyMode(); return; }
  runNowBtn.disabled = true;
  metaEl.textContent = 'Starting the digest...';
  try {
    const r = await api('/api/run?force=1', { method: 'POST' });
    datePick.value = r.date || datePick.value;
    if (r.digest) {
      renderDigest(r.digest);
      await loadHistory();
      return;
    }
    await pollJob(r.date);
  } catch (e) {
    if (tokenProblem(e.message)) { metaEl.innerHTML = '<span class="error-text">A valid token is needed to run.</span>'; return; }
    metaEl.innerHTML = `<span class="error-text">Run failed: ${escapeHtml(e.message)}</span>`;
  } finally {
    stopPolling();
    runNowBtn.disabled = !hasToken();
    runNowBtn.hidden = !hasToken();
  }
}

/* Everyone can see whether the daily run is on, from the cron or from a click. */
let jobWatchTimer = null;
let lastJobRunning = false;

function timeOf(iso) {
  const d = new Date(iso || '');
  if (isNaN(d.getTime())) return '';
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function feedsNote(feeds) {
  if (!Array.isArray(feeds) || !feeds.length) return '';
  const ok = feeds.filter(f => !f.error).length;
  const total = feeds.reduce((n, f) => n + (Number(f.count) || 0), 0);
  const failed = feeds.filter(f => f.error).map(f => '“' + f.query + '”');
  let note = ' Feeds answered: ' + ok + ' of ' + feeds.length + ', ' + total + ' articles.';
  if (failed.length) note += ' Failed: ' + failed.join(', ') + '.';
  return note;
}

function renderJobState(s) {
  jobStateEl.className = 'job-state';
  if (!s) { jobStateEl.hidden = true; return; }
  if (s.running) {
    jobStateEl.hidden = false;
    jobStateEl.className = 'job-state running';
    const when = s.started_at ? ' since ' + timeOf(s.started_at) : '';
    jobStateEl.textContent = 'Daily run in progress' + when + '. New stories replace the current ones when it finishes.';
    return;
  }
  if (s.status === 'error') {
    jobStateEl.hidden = false;
    jobStateEl.className = 'job-state bad';
    const when = s.finished_at ? ' at ' + timeOf(s.finished_at) : '';
    jobStateEl.textContent = 'The last daily run failed' + when + '.'
      + (hasToken() ? ' Pick that day in Day records to read the error.' : '');
    return;
  }
  if (s.status === 'ok' && s.finished_at) {
    jobStateEl.hidden = false;
    jobStateEl.textContent = 'Last daily run finished at ' + timeOf(s.finished_at) + ' (' + (s.date || 'today') + ').'
      + feedsNote(s.feeds);
    return;
  }
  // After a restart the live state is empty; the saved day still says what ran.
  const last = s.last_digest;
  if (s.status === 'idle' && last && last.created_at) {
    jobStateEl.hidden = false;
    const stories = last.selected_count == null ? '' : ' with ' + last.selected_count + ' stories';
    jobStateEl.textContent = 'Newest digest: ' + last.date + ', run started at ' + timeOf(last.created_at)
      + stories + '.';
    return;
  }
  jobStateEl.hidden = true;
}

async function checkJob() {
  if (jobWatchTimer) { clearTimeout(jobWatchTimer); jobWatchTimer = null; }
  if (document.hidden) { scheduleJobCheck(60000); return; }
  let s = null;
  try { s = await api('/api/status'); } catch (e) { /* reading must not break */ }
  if (s) {
    renderJobState(s);
    if (lastJobRunning && !s.running) {
      // A run (cron or another tab) just ended: show the new stories.
      if (!pollTimer) {
        await loadDigestByDate(datePick.value || todayStr());
        await loadHistory();
      }
    }
    lastJobRunning = !!s.running;
  }
  scheduleJobCheck(s && s.running ? 5000 : 60000);
}

function scheduleJobCheck(ms) {
  if (jobWatchTimer) clearTimeout(jobWatchTimer);
  jobWatchTimer = setTimeout(checkJob, ms);
}

function startJobWatch() {
  checkJob();
  document.addEventListener('visibilitychange', () => { if (!document.hidden) checkJob(); });
}

function reloadAll() {
  if (hasToken()) loadProfile();
  loadHistory();
  loadDigestByDate(datePick.value);
}

function saveToken() {
  setToken(tokenInput.value.trim());
  clearTokenProblem();
  applyMode();
  profileStatus.textContent = hasToken() ? 'Token saved on this device.' : '';
  reloadAll();
  checkJob();
}

/* The token stays in this browser only. */
tokenInput.addEventListener('input', () => { setToken(tokenInput.value.trim()); clearTokenProblem(); });
tokenInput.addEventListener('change', () => { if (hasToken()) saveToken(); else applyMode(); });
tokenInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') { e.preventDefault(); tokenInput.blur(); saveToken(); }
});

saveTokenBtn.addEventListener('click', saveToken);
saveProfileBtn.addEventListener('click', saveProfile);
runNowBtn.addEventListener('click', runNow);
refreshBtn.addEventListener('click', () => { loadDigestByDate(datePick.value); loadHistory(); });
datePick.addEventListener('change', () => { loadDigestByDate(datePick.value); loadHistory(); });

tokenInput.value = getToken();
datePick.value = todayStr();
applyMode();
reloadAll();
startJobWatch();
