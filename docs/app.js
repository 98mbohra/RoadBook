/* Road Storyteller player: GPS (or simulated drive) -> pre-recorded hooks and stories. */
'use strict';
const TRIP = new URLSearchParams(location.search).get('trip') || 'wlg-akl';
const BASE = `trips/${TRIP}/`;
const CACHE = 'road-storyteller-v1';
const $ = (id) => document.getElementById(id);

let trip = null, stops = [], route = [];
let mode = null;                 // 'gps' | 'sim'
let along = null, speed = 0, offRoute = false, prev = null;
let queue = [], playing = null;  // playing = {stop, part: 'hook'|'story'}
let moreStop = null, moreTimer = null;
let wakeLock = null, watchId = null;
const played = new Set(JSON.parse(localStorage.getItem('played:' + TRIP) || '[]'));
const audio = new Audio();
audio.preload = 'auto';

/* ---------- geometry: project a position onto the route ---------- */
let kx = 1, ky = 1;
function prepRoute() {
  const lat0 = route.reduce((s, p) => s + p[0], 0) / route.length;
  ky = 6371008.8 * Math.PI / 180;
  kx = ky * Math.cos(lat0 * Math.PI / 180);
}
function project(lat, lon) {
  const x = lon * kx, y = lat * ky;
  let best = { d: Infinity };
  for (let i = 0; i < route.length - 1; i++) {
    const a = route[i], b = route[i + 1];
    const x1 = a[1] * kx, y1 = a[0] * ky, dx = b[1] * kx - x1, dy = b[0] * ky - y1;
    const L2 = dx * dx + dy * dy;
    const t = L2 ? Math.max(0, Math.min(1, ((x - x1) * dx + (y - y1) * dy) / L2)) : 0;
    const d = Math.hypot(x - (x1 + t * dx), y - (y1 + t * dy));
    if (d < best.d) best = { d, along: a[2] + t * (b[2] - a[2]) };
  }
  return best;
}

/* ---------- position handling and triggering ---------- */
function onPosition(lat, lon, gpsSpeed, accuracy) {
  const now = performance.now();
  const p = project(lat, lon);
  // generous: the stored route may go through a town centre that the highway bypasses (e.g. Hamilton)
  offRoute = p.d > 8000;
  if (gpsSpeed != null && gpsSpeed >= 0) speed = gpsSpeed;
  else if (prev && now > prev.t) speed = Math.max(0, (p.along - prev.along) / ((now - prev.t) / 1000));
  prev = { t: now, along: p.along };
  along = p.along;
  setPill('status-gps', mode === 'sim' ? 'Simulated' : `GPS ±${Math.round(accuracy || 0)} m`,
          offRoute ? 'warn' : 'ok');
  if (!offRoute) checkTriggers();
  else lastAlong = along;          // don't replay everything passed while off the route
  render();
}

function leadMetres() {           // start the hook ~40 s before passing, 600–2000 m
  return Math.max(600, Math.min(2000, (mode === 'sim' ? realSpeed : speed) * 40));
}

let lastAlong = null;
function checkTriggers() {
  // fire each stop once its trigger zone (lead metres before it) is reached or crossed since the last fix,
  // so a GPS gap or a fast simulation can't jump over it
  const lead = leadMetres();
  const from = lastAlong == null ? along : Math.min(lastAlong, along);
  for (const s of stops) {
    const ahead = s.along_m - along;
    if (ahead > lead) break;                    // stops are sorted by along_m
    if (played.has(s.id) || queue.includes(s) || (playing && playing.stop === s)) continue;
    if (s.along_m + 300 > from) enqueue(s);
  }
  lastAlong = along;
}

function enqueue(stop) {
  queue.push(stop);
  if (!playing) playNext();
}

function playNext() {
  while (queue.length) {
    const s = queue.shift();
    if (mode === 'gps' && along != null && along - s.along_m > 1500) continue;   // well past it: skip
    return play(s, 'hook');
  }
}

function markPlayed(stop) {
  played.add(stop.id);
  localStorage.setItem('played:' + TRIP, JSON.stringify([...played]));
}

/* ---------- audio ---------- */
function play(stop, part) {
  stopAudio(false);
  playing = { stop, part };
  if (part === 'hook') { markPlayed(stop); setMore(null); }
  const src = stop[part + '_audio'];
  if (src) {
    audio.src = BASE + src;
    audio.play().catch(() => speak(stop[part + '_text']));
  } else {
    speak(stop[part + '_text']);
  }
  render();
}

let speakTimer = null;
function speak(text) {             // fallback: the phone's own voice
  speechSynthesis.cancel();
  clearTimeout(speakTimer);
  const mine = playing;
  const finish = () => { clearTimeout(speakTimer); if (playing === mine) onAudioEnd(); };
  const u = new SpeechSynthesisUtterance(text || '');
  const v = speechSynthesis.getVoices().find((v) => /en-(NZ|AU|GB)/.test(v.lang));
  if (v) u.voice = v;
  u.onend = finish;
  u.onerror = finish;
  speechSynthesis.speak(u);
  // iOS sometimes never fires onend: give up after the time the words should take, plus slack
  const words = String(text || '').split(/\s+/).length;
  speakTimer = setTimeout(finish, (words / 2.3 + 4) * 1000);
}

function stopAudio(clear = true) {
  clearTimeout(speakTimer);
  audio.pause();
  speechSynthesis.cancel();
  if (clear) { playing = null; render(); }
}

function onAudioEnd() {
  const done = playing;
  playing = null;
  if (done && done.part === 'hook' && done.stop.story_text) setMore(done.stop);
  if (queue.length) setTimeout(playNext, 1200);
  render();
}
audio.addEventListener('ended', onAudioEnd);
audio.addEventListener('error', () => { if (playing) speak(playing.stop[playing.part + '_text']); });

function setMore(stop) {
  moreStop = stop;
  clearTimeout(moreTimer);
  if (stop) {
    moreTimer = setTimeout(() => setMore(null), 90000);   // offer "more" for 90 s
    if (localStorage.getItem('listen') === '1') listenForMore();
  }
  render();
}

function playMore() {
  if (moreStop) { const s = moreStop; setMore(null); queue = queue.filter((q) => q !== s); play(s, 'story'); }
}

/* optional: say "more" (best effort - iOS speech recognition is flaky) */
function listenForMore() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) return;
  try {
    const r = new SR();
    r.lang = 'en-NZ'; r.interimResults = true; r.maxAlternatives = 3;
    r.onresult = (e) => {
      const said = [...e.results].map((x) => x[0].transcript).join(' ').toLowerCase();
      if (/\b(more|yes|tell me)\b/.test(said)) { r.abort(); playMore(); }
    };
    r.start();
    setTimeout(() => { try { r.stop(); } catch (_) {} }, 8000);
  } catch (_) { /* ignore */ }
}

/* ---------- simulated drive ---------- */
let simTimer = null, simT = 0, simPaused = false, realSpeed = 0, simLast = 0;
function startSim() {
  const km = +$('sim-km').value;
  const i = route.findIndex((p) => p[2] >= km * 1000);
  simT = route[Math.max(0, i)][3];
  simLast = performance.now();
  clearInterval(simTimer);
  simTimer = setInterval(simTick, 200);
  lastAlong = null;
}
function simTick() {
  const now = performance.now(), dt = (now - simLast) / 1000;
  simLast = now;
  // wait while a story or hook is playing, so every story is heard at any speed
  if (simPaused || playing) return;
  simT += Math.min(dt, 0.5) * +$('sim-speed').value;
  const end = route[route.length - 1];
  if (simT >= end[3]) { clearInterval(simTimer); simT = end[3]; }
  let lo = 0, hi = route.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (route[m][3] <= simT) lo = m; else hi = m; }
  const a = route[lo], b = route[hi], f = b[3] > a[3] ? (simT - a[3]) / (b[3] - a[3]) : 0;
  realSpeed = b[3] > a[3] ? (b[2] - a[2]) / (b[3] - a[3]) : realSpeed;
  onPosition(a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), null, 0);
}

/* ---------- GPS ---------- */
function startGps() {
  if (!navigator.geolocation) { alert('No GPS available in this browser.'); return; }
  watchId = navigator.geolocation.watchPosition(
    (pos) => onPosition(pos.coords.latitude, pos.coords.longitude, pos.coords.speed, pos.coords.accuracy),
    (err) => setPill('status-gps', 'GPS: ' + err.message, 'warn'),
    { enableHighAccuracy: true, maximumAge: 2000, timeout: 30000 });
}

/* ---------- screen, offline ---------- */
async function keepAwake() {
  try { if ('wakeLock' in navigator) wakeLock = await navigator.wakeLock.request('screen'); } catch (_) {}
}
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && mode) keepAwake(); });

async function cacheEverything() {
  if (!('caches' in window)) return setPill('status-offline', 'Offline: unsupported', 'warn');
  const urls = ['./', 'index.html', 'app.js', 'style.css', 'manifest.webmanifest', BASE + 'trip.json'];
  for (const s of stops) for (const k of ['hook_audio', 'story_audio']) if (s[k]) urls.push(BASE + s[k]);
  const cache = await caches.open(CACHE);
  let done = 0;
  for (const u of urls) {
    try { if (!(await cache.match(u))) await cache.add(u); } catch (_) {}
    done++;
    setPill('status-offline', `Saving ${Math.round(100 * done / urls.length)}%`, 'warn');
  }
  const missing = (await Promise.all(urls.map((u) => cache.match(u)))).filter((r) => !r).length;
  setPill('status-offline', missing ? `Offline: ${missing} missing` : 'Offline ready', missing ? 'warn' : 'ok');
}

/* ---------- UI ---------- */
function setPill(id, text, cls) { const el = $(id); el.textContent = text; el.className = 'pill ' + (cls || ''); }
function fmtKm(m) { return m < 1000 ? `${Math.round(m / 10) * 10} m` : `${(m / 1000).toFixed(1)} km`; }

function render() {
  const now = $('now');
  now.classList.toggle('playing', !!playing);
  if (playing) {
    $('now-label').textContent = playing.part === 'hook' ? 'Now' : 'The full story';
    $('now-name').textContent = playing.stop.name;
    $('now-dist').textContent = '';
  } else if (along != null) {
    const next = stops.find((s) => !played.has(s.id) && s.along_m > along - 300);
    $('now-label').textContent = offRoute ? 'Off the route' : 'Next story';
    $('now-name').textContent = next ? next.name : 'That’s all for this trip';
    $('now-dist').textContent = next && !offRoute
      ? `in ${fmtKm(Math.max(0, next.along_m - along))}` + (speed > 3 ? ` · ~${Math.max(1, Math.round((next.along_m - along) / speed / 60))} min` : '')
      : '';
  }
  $('btn-more').disabled = !moreStop;
  $('btn-more').textContent = moreStop ? `More about ${moreStop.name}` : 'More';
  if (along != null) $('progress').textContent = `${Math.round(along / 1000)} km of ${Math.round(route[route.length - 1][2] / 1000)} · ${played.size}/${stops.length} played`;
}

function renderList() {
  const ol = $('stop-list');
  ol.innerHTML = '';
  for (const s of stops) {
    const li = document.createElement('li');
    if (played.has(s.id)) li.className = 'played';
    const src = (s.sources || []).map((x) => `<a href="${x.url}" target="_blank" rel="noopener">${esc(x.title)}</a>${x.licence ? ' (' + esc(x.licence) + ')' : ''}`).join('; ');
    li.innerHTML = `<b>${esc(s.name)}</b> ${s.maori ? '✦' : ''} ${s.flags && s.flags.length ? '⚑' : ''}
      <span class="sub">· ${Math.round(s.along_m / 1000)} km, ${esc(s.side || '')}</span>
      <div class="story">${esc(s.hook_text)}</div>
      <details><summary>Full story</summary><div class="story">${esc(s.story_text)}</div></details>
      ${s.flags && s.flags.length ? `<div class="flag">⚑ ${s.flags.map(esc).join('<br>⚑ ')}</div>` : ''}
      ${s.maori_note ? `<div class="flag">✦ ${esc(s.maori_note)}</div>` : ''}
      <div class="sub">Sources: ${src}</div>
      <button class="small" data-play="${s.id}">Play</button>`;
    ol.appendChild(li);
  }
}
const esc = (t) => String(t || '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

function show(id) {
  for (const s of document.querySelectorAll('.screen')) s.classList.add('hidden');
  $(id).classList.remove('hidden');
}

function begin(m) {
  mode = m;
  // a user tap unlocks audio on iOS: play a silent blip now so later playback is allowed
  audio.src = 'data:audio/mp3;base64,SUQzBAAAAAAAI1RTU0UAAAAPAAADTGF2ZjU4Ljc2LjEwMAAAAAAAAAAAAAAA//tQxAADB8AhSmxhIIEVCSiJrDCQBTcu3UrAIwUdkRgQbFAZC1CQEwTJ9mjRvBA4UOLD8nKVOWfh+UlK3z/177OXrfOdKl7pyn3Xf//WreyTRUoAWgBgkOAGbZHBgG1OF6zM82DWbZaUmMBptgQhGjsyYqc9ae9XFz280948NMBWInljyzsNRFLPWdnZGWrddDsjK1unuSrVN9jJsK8KuQtQCtMBjCEtImISdNKJOopIpBFpNSMbIHCSRpRR5iakjTiyzLhchUUBwCgyKiweBv/7UsQbg8isVNoMPMjAAAA0gAAABEVFGmgqK////9bP/6XCykxBTUUzLjEwMKqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq';
  audio.play().catch(() => {});
  speechSynthesis.speak(new SpeechSynthesisUtterance(''));
  keepAwake();
  show('screen-drive');
  $('sim-controls').classList.toggle('hidden', m !== 'sim');
  if (m === 'sim') startSim(); else startGps();
  render();
}

async function init() {
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
  trip = await (await fetch(BASE + 'trip.json')).json();
  route = trip.route; stops = trip.stops.sort((a, b) => a.along_m - b.along_m);
  prepRoute();
  $('trip-name').textContent = `${trip.name} · ${stops.length} stories`;
  $('sim-km').max = Math.round(route[route.length - 1][2] / 1000);
  $('sim-km').oninput = () => { $('sim-km-val').textContent = $('sim-km').value + ' km'; if (mode === 'sim') startSim(); };
  $('btn-drive').onclick = () => begin('gps');
  $('btn-sim').onclick = () => begin('sim');
  $('btn-more').onclick = playMore;
  $('btn-stop').onclick = () => { queue = []; stopAudio(); };
  $('btn-replay').onclick = () => { const s = playing ? playing.stop : (moreStop || [...stops].reverse().find((x) => played.has(x.id))); if (s) play(s, 'hook'); };
  $('btn-sim-pause').onclick = () => { simPaused = !simPaused; $('btn-sim-pause').textContent = simPaused ? 'Resume' : 'Pause'; };
  $('btn-menu').onclick = () => { renderList(); show('screen-menu'); };
  $('btn-close-menu').onclick = () => show(mode ? 'screen-drive' : 'screen-start');
  $('btn-reset').onclick = () => { if (confirm('Forget which stories have played?')) { played.clear(); localStorage.removeItem('played:' + TRIP); renderList(); render(); } };
  $('stop-list').onclick = (e) => { const id = e.target.dataset.play; if (id) { const s = stops.find((x) => x.id === id); show(mode ? 'screen-drive' : 'screen-start'); play(s, 'hook'); } };
  if ('SpeechRecognition' in window || 'webkitSpeechRecognition' in window) {
    const b = document.createElement('button');
    b.className = 'small';
    const lbl = () => (b.textContent = `Listen for “more”: ${localStorage.getItem('listen') === '1' ? 'on' : 'off'}`);
    b.onclick = () => { localStorage.setItem('listen', localStorage.getItem('listen') === '1' ? '0' : '1'); lbl(); };
    lbl();
    $('btn-reset').before(b);
  }
  cacheEverything();
}
init();
