const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const api = (p, body) => fetch('/api' + p, body === undefined ? {} : {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body)}).then(r => r.json());
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const pretty = m => (m || '').replace(/^de_/, '').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());

// ---------- tabs ----------
function show(tab) {
  $$('.tab').forEach(t => t.classList.toggle('on', t.id === 'tab-' + tab));
  $$('nav button').forEach(b => b.classList.toggle('on', b.dataset.tab === tab));
  if (tab === 'matches') loadMatches();
  if (tab === 'review') loadReview();
  if (tab === 'setup') loadSetup();
  try { localStorage.setItem('tab', tab); } catch {}
}
document.addEventListener('click', e => { const b = e.target.closest('[data-tab]'); if (b) show(b.dataset.tab); });

// ---------- setup ----------
let setupState = null;
async function loadSetup() {
  setupState = await api('/setup/state');
  const it = setupState.items;
  $$('#step-games input').forEach(i => i.checked = it.games.value.includes(i.value));
  $('#step-games').classList.toggle('done', it.games.done);
  const showIf = (id, cond) => $(id).classList.toggle('hidden', !cond);
  showIf('#step-binds', it.binds.needed); showIf('#step-gsi', it.gsi.needed); showIf('#step-pointer', it.pointer.needed); showIf('#step-shortcut', it.shortcut?.needed);
  $('#step-shortcut').classList.toggle('done', !!it.shortcut?.done);
  if (it.shortcut?.done) $('#shortcut-result').innerHTML = `<span class=ok>Added.</span>`;
  $('#step-binds').classList.toggle('done', it.binds.done);
  $('#step-gsi').classList.toggle('done', it.gsi.done);
  $('#step-pointer').classList.toggle('done', it.pointer.done);
  if (it.binds.done && !$('#binds-result').innerHTML) renderBinds(it.binds);
  if (it.gsi.done) $('#gsi-result').innerHTML = `<span class=ok>Installed</span> <small>${esc(it.gsi.cfg_dir)}</small>`;
  else if (it.gsi.needed && !it.gsi.cfg_dir) $('#gsi-result').innerHTML = `<span class=warn>${esc(it.gsi.detail)}</span>`;
  if (it.pointer.done) $('#pointer-result').innerHTML = `<span class=ok>Already off — nice.</span>`;
  $('#setup-done').classList.toggle('hidden', !setupState.complete);
  renderGamePick(it.games.value);
  loadShare();
}
function renderBinds(b) {
  let h = `<span class=ok>Got it.</span> Sensitivity <b>${esc(b.sens ?? '?')}</b>.`;
  if (b.warnings?.length) h += `<ul>${b.warnings.map(w => `<li class=warn>${esc(w)}</li>`).join('')}</ul>`;
  else if (b.uncaptured?.length) h += `<ul>${b.uncaptured.map(u => `<li class=warn>Casts on ${esc(Object.values(u)[0])} won't be tracked</li>`).join('')}</ul>`;
  $('#binds-result').innerHTML = h;
}
$$('#step-games input').forEach(i => i.onchange = async () => {
  await api('/setup/games', {games: $$('#step-games input:checked').map(x => x.value)});
  loadSetup();
});
async function action(btn, path, resultEl, onOk, busyText) {
  const old = btn.textContent; btn.disabled = true; btn.textContent = busyText || 'Working…';
  const r = await api(path, {});
  btn.disabled = false; btn.textContent = old;
  if (r.ok) onOk(r); else $(resultEl).innerHTML = `<span class=err>${esc(r.error || 'Something went wrong.')}</span>`;
  loadSetup();
}
$('#btn-binds').onclick = () => action($('#btn-binds'), '/setup/fetch-binds', '#binds-result', renderBinds, 'Reading from Riot…');
$('#btn-gsi').onclick = () => action($('#btn-gsi'), '/setup/install-gsi', '#gsi-result', r => $('#gsi-result').innerHTML = `<span class=ok>Installed.</span> <small>${esc(r.path)}</small>`);
$('#btn-shortcut').onclick = () => action($('#btn-shortcut'), '/setup/install-shortcuts', '#shortcut-result', () => $('#shortcut-result').innerHTML = `<span class=ok>Added.</span> Look for <b>Magneto Tracker</b> on your Desktop.`);
async function loadShare() {
  const s = await api('/share/state');
  $('#share-toggle').checked = s.enabled;
  $('#step-share').classList.toggle('done', s.enabled);
  $('#step-share').classList.toggle('hidden', !s.configured);
  let h = '';
  if (s.enabled) {
    h = s.pending ? `${s.pending} file${s.pending > 1 ? 's' : ''} waiting to send · ${s.uploaded} sent` : `<span class=ok>Up to date</span> · ${s.uploaded} sent`;
    if (s.last_error) h += ` · <span class=warn>couldn't reach the server (${esc(s.last_error)}), retrying in ${Math.ceil(s.in_backoff_s / 60)} min</span>`;
  }
  $('#share-result').innerHTML = h;
}
$('#share-toggle').onchange = async () => { await api('/share/enable', {enabled: $('#share-toggle').checked}); loadShare(); };
setInterval(() => { if ($('#tab-setup').classList.contains('on')) loadShare(); }, 15000);
$('#btn-pointer').onclick = () => action($('#btn-pointer'), '/setup/fix-pointer-precision', '#pointer-result', () => $('#pointer-result').innerHTML = `<span class=ok>Off.</span> If your mouse doesn't feel different, sign out and back in to Windows once.`);

// ---------- session ----------
let status = {state: 'idle'}, game = null;
function renderGamePick(games) {
  const el = $('#game-pick');
  if (!games?.length) { el.innerHTML = `<button data-tab="setup">Choose your game in Setup →</button>`; return; }
  if (!game || !games.includes(game)) { try { game = localStorage.getItem('game'); } catch {} if (!games.includes(game)) game = games[0]; }
  el.innerHTML = games.map(g => `<button class="${g === game ? 'on' : ''}" data-game="${g}">${g === 'cs2' ? 'CS2' : 'Valorant'}</button>`).join('');
  el.querySelectorAll('button').forEach(b => b.onclick = () => { if (status.state !== 'idle') return; game = b.dataset.game; try { localStorage.setItem('game', game); } catch {} renderGamePick(games); });
}
$('#start').onclick = async () => {
  if (status.state === 'idle') {
    if (!game) { show('setup'); return; }
    const r = await api('/session/start', {game, hours: 12});
    if (r.detail && !r.state) alert(r.detail);
  } else await api('/session/stop');
};
function fmtElapsed(s) { const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return h ? `${h}:${String(m).padStart(2, '0')}` : `${m}:${String(s % 60).padStart(2, '0')}`; }
function renderStatus() {
  const s = status, idle = s.state === 'idle', busy = s.state === 'processing';
  const b = $('#start');
  b.textContent = idle ? 'Start' : busy ? '…' : 'Stop';
  b.className = 'start' + (idle ? '' : busy ? ' busy' : ' stop');
  $('#dot').className = 'dot ' + s.state;
  $('#status-line').textContent = s.detail || s.state;
  $('#hint').textContent = idle ? 'Press Start, then go play. Matches are detected on their own — you can close this tab.'
    : s.state === 'in_match' ? 'Recording. Report lands when the match ends.' : 'Leave this running. Go play.';
  $('#session-stats').classList.toggle('hidden', idle);
  $('#st-elapsed').textContent = fmtElapsed(s.elapsed_s || 0);
  $('#st-matches').textContent = s.matches_this_session || 0;
  $('#st-round').textContent = s.round ? s.round + (s.score ? ` (${s.score})` : '') : '–';
  $$('#game-pick button').forEach(x => x.disabled = !idle);
}
setInterval(() => { if (status.session_started) { status.elapsed_s = (status.elapsed_s || 0) + 1; $('#st-elapsed').textContent = fmtElapsed(status.elapsed_s); } }, 1000);
function addSessionCard(url) {
  const f = url.split('/').pop(), m = f.match(/^(\d{8}_\d{4})_(val_)?(.+?)(_rounds)?\.html$/);
  const map = m ? pretty(m[3]) : f, kind = m && m[4] ? 'Round context' : 'Aim report';
  const c = document.createElement('div'); c.className = 'card';
  c.innerHTML = `<span class="chip new">NEW</span><span class=map>${esc(map)}</span><span class=when>${kind}</span><span class=spacer></span><span class=num>Open →</span>`;
  c.onclick = () => openReport(url, map);
  $('#session-reports').prepend(c);
}
function log(line) { const p = $('#log'); p.textContent += line + '\n'; p.scrollTop = p.scrollHeight; }
function connect() {
  const es = new EventSource('/api/events');
  es.addEventListener('status', e => { status = JSON.parse(e.data); renderStatus(); });
  es.addEventListener('report', e => { const d = JSON.parse(e.data); addSessionCard(d.url); log('REPORT ' + d.url); });
  es.addEventListener('log', e => log(JSON.parse(e.data).line));
  es.onerror = () => { es.close(); setTimeout(connect, 2000); };
}

// ---------- matches ----------
let allMatches = [], filter = {game: null, verdict: null};
async function loadMatches() {
  allMatches = await api('/matches');
  const games = [...new Set(allMatches.map(m => m.game))], verdicts = [...new Set(allMatches.map(m => m.verdict).filter(Boolean))];
  $('#chips').innerHTML = [['game', null, 'All'], ...games.map(g => ['game', g, g === 'cs2' ? 'CS2' : 'Valorant']), ...verdicts.map(v => ['verdict', v, v])]
    .map(([k, v, l]) => `<button data-k="${k}" data-v="${v ?? ''}" class="${filter[k] === v ? 'on' : ''}">${esc(l)}</button>`).join('');
  $('#chips').querySelectorAll('button').forEach(b => b.onclick = () => { const k = b.dataset.k, v = b.dataset.v || null; filter[k] = filter[k] === v ? null : v; if (k === 'game' && !v) filter.verdict = null; loadMatches(); });
  const rows = allMatches.filter(m => (!filter.game || m.game === filter.game) && (!filter.verdict || m.verdict === filter.verdict));
  $('#matches-empty').classList.toggle('hidden', rows.length > 0);
  $('#matches').innerHTML = rows.map((m, i) => `<div class=card data-i="${allMatches.indexOf(m)}">
    <span class="chip game">${m.game === 'cs2' ? 'CS2' : 'VAL'}</span>
    <div><div class=map>${esc(pretty(m.map))}</div><div class=when>${esc(m.date || '')}${m.mode ? ' · ' + esc(m.mode) : ''}</div></div>
    ${m.verdict ? `<span class="chip ${esc(m.verdict)}">${esc(m.verdict)}</span>` : ''}
    <span class=spacer></span>
    ${m.score ? `<span class=num>${m.score[0]}–${m.score[1]}</span>` : m.kda ? `<span class=num>${m.kda.join('/')}</span>` : ''}
    ${m.coach_url ? `<span class=chip>+ rounds</span>` : ''}
  </div>`).join('');
  $('#matches').querySelectorAll('.card').forEach(c => c.onclick = () => openMatch(allMatches[+c.dataset.i]));
}
function openReport(url, title, coach) {
  $('#match-list').classList.add('hidden'); $('#match-view').classList.remove('hidden');
  $('#view-title').textContent = title; $('#frame').src = url;
  $('#view-input').classList.add('hidden'); $('#view-coach').classList.add('hidden');
  show('matches');
}
function openMatch(m) {
  openReport(m.report_url || m.coach_url, `${pretty(m.map)} · ${m.date || ''}`);
  if (m.report_url && m.coach_url) {
    $('#view-input').classList.remove('hidden'); $('#view-coach').classList.remove('hidden');
    $('#view-input').onclick = () => $('#frame').src = m.report_url;
    $('#view-coach').onclick = () => $('#frame').src = m.coach_url;
  }
}
$('#back').onclick = () => { $('#match-view').classList.add('hidden'); $('#match-list').classList.remove('hidden'); $('#frame').src = 'about:blank'; loadMatches(); };

// ---------- review ----------
async function loadReview() {
  $('#review').innerHTML = '<p class=empty>Crunching your matches…</p>';
  const r = await api('/review');
  if (r.error) { $('#review').innerHTML = `<p class=empty>${esc(r.error)}</p>`; return; }
  const a = r.agg, rows = r.matches.slice().reverse();
  const kpi = (v, l) => `<div class=kpi><b>${v ?? '–'}</b><span>${l}</span></div>`;
  const avg = k => rows.length ? Math.round(rows.reduce((s, m) => s + (m[k] || 0), 0) / rows.length) : null;
  $('#review').innerHTML = `<div class=kpis>
    ${kpi(a.matches, 'matches')}${kpi(a.matches ? Math.round(100 * a.won / a.matches) + '%' : null, 'win rate')}
    ${kpi(avg('hs_pct') != null ? avg('hs_pct') + '%' : null, 'headshot %')}${kpi(avg('acs'), 'avg combat score')}
    ${kpi(avg('adr'), 'avg damage / round')}${kpi(avg('dddr'), 'damage delta / round')}
    ${kpi(a.deaths_traded_pct != null ? a.deaths_traded_pct + '%' : null, 'deaths traded')}${kpi(a.deaths_outnum_pct != null ? a.deaths_outnum_pct + '%' : null, 'deaths outnumbered')}
    ${kpi(a.fd_total, 'first deaths')}${kpi(a.fb_total, 'first bloods')}
  </div>
  <h2>Match by match</h2><div class=tw><table><tr><th>Date</th><th>Map</th><th>Agent</th><th>Result</th><th>K/D/A</th><th>HS%</th><th>ACS</th><th>ADR</th><th>KAST</th><th>RR</th><th>Verdict</th></tr>
  ${rows.map(m => `<tr><td>${m.start ? new Date(m.start).toLocaleDateString() : ''}</td><td>${esc(m.map)}</td><td>${esc(m.agent)}</td>
    <td>${m.won ? 'W' : 'L'} ${esc(m.score)}</td><td>${m.k}/${m.d}/${m.a}</td><td>${m.hs_pct ?? ''}</td><td>${m.acs}</td><td>${m.adr}</td><td>${m.kast_pct}%</td>
    <td>${m.rr != null ? (m.rr > 0 ? '+' : '') + m.rr : ''}</td><td><span class="chip ${esc(m.verdict)}">${esc(m.verdict)}</span></td></tr>`).join('')}</table></div>
  <h2 style="margin-top:28px">By role</h2><div class=tw><table><tr><th>Role</th><th>Matches</th><th>Win %</th><th>K/D</th><th>ADR</th><th>FB</th><th>FD</th></tr>
  ${Object.entries(a.by_role || {}).map(([role, b]) => `<tr><td>${esc(role)}</td><td>${b.m}</td><td>${Math.round(100 * b.w / b.m)}%</td><td>${b.d ? (b.k / b.d).toFixed(2) : b.k}</td><td>${b.adr}</td><td>${b.fb}</td><td>${b.fd}</td></tr>`).join('')}</table></div>`;
}

// ---------- update ----------
async function pollUpdate() {
  const u = await api('/update');
  const b = $('#update'), btn = $('#update-btn'), t = $('#update-text');
  if (!u.available) { b.classList.add('hidden'); return; }
  b.classList.remove('hidden');
  if (u.ready) { t.textContent = `Version ${u.latest.version} downloaded.`; btn.textContent = 'Restart to finish'; btn.onclick = () => api('/update/apply', {}).then(() => { t.textContent = 'Restarting… this page will reconnect in a few seconds.'; setTimeout(() => location.reload(), 6000); }); }
  else if (u.downloading) { t.textContent = `Downloading ${u.latest.version}… ${u.progress}%`; btn.disabled = true; }
  else { t.textContent = `Version ${u.latest.version} is available (you have ${u.current}).`; btn.disabled = false; btn.textContent = 'Update now'; btn.onclick = () => api('/update/download', {}).then(pollUpdate); }
  if (u.error) t.textContent = u.error;
  if (u.downloading) setTimeout(pollUpdate, 800);
}

// ---------- boot ----------
(async () => {
  const meta = await api('/meta');
  $('#meta').textContent = 'v' + meta.version + (meta.fake ? ' · demo mode' : '');
  status = await api('/status'); renderStatus();
  await loadSetup();
  let tab = 'session'; try { tab = localStorage.getItem('tab') || tab; } catch {}
  if (!setupState.complete && status.state === 'idle') tab = 'setup';
  show(tab);
  connect();
  pollUpdate(); setInterval(pollUpdate, 30 * 60 * 1000);
})();
