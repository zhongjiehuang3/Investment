import { uiText, locale, setupLanguage, languageButton } from "./language.js";
import { researchText } from "./research-text.js";

setupLanguage();
const app = document.getElementById('app');
const dialog = document.getElementById('detail-dialog');
const drawer = document.getElementById('detail-body');
const toast = document.getElementById('toast');
const routeLabels = {
  overview: uiText("Overview"),
  cognition: uiText("Research"),
  decision: uiText("Decisions"),
  learning: uiText("Learning"),
  validation: uiText("Validation"),
};
const aliases = {
  map: 'cognition/industry',
  company: 'cognition/company',
  lab: 'decision/valuation',
  portfolio: 'decision',
};
const subpages = {
  'cognition/company': 'company',
  'cognition/industry': 'map',
  'decision/valuation': 'lab',
};
const routes = Object.keys(routeLabels);
const iconPaths = {
  overview:
    '<rect x="3" y="3" width="7" height="8" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="15" width="7" height="6" rx="1.5"/>',
  map: '<circle cx="5" cy="12" r="2.4"/><circle cx="18.5" cy="5" r="2.4"/><circle cx="18.5" cy="19" r="2.4"/><path d="m7.1 10.9 9.2-4.7m-9.2 7 9.2 4.6"/>',
  company: '<path d="M3 21h18M6 21V5l8-2v18m0-13h4v13M9 8h1m-1 4h1m-1 4h1"/>',
  lab: '<path d="M8 3h8m-7 0v6l-5.2 9.1a2 2 0 0 0 1.7 2.9h13a2 2 0 0 0 1.7-2.9L15 9V3M7 15h10"/>',
  portfolio:
    '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M3 12c5 2.5 13 2.5 18 0m-10 1h2"/>',
  lock: '<rect x="5.5" y="10" width="13" height="11" rx="2"/><path d="M8.5 10V7a3.5 3.5 0 0 1 7 0v3m-3.5 4v2"/>',
  logout: '<path d="M10 4H5.5A1.5 1.5 0 0 0 4 5.5v13A1.5 1.5 0 0 0 5.5 20H10m4-13 5 5-5 5m-5-5h10"/>',
  settings:
    '<path d="M4 6h9m4 0h3M4 12h2m4 0h10M4 18h11m4 0h1"/><circle cx="15" cy="6" r="2"/><circle cx="8" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.8"/><path d="m16 16 4.5 4.5"/>',
  cash: '<rect x="3" y="6" width="18" height="13" rx="2"/><circle cx="12" cy="12.5" r="3"/><path d="M6.5 10h.1m11 5h.1"/>',
  quality: '<path d="M3 20h18M5 16v-4m5 4V9m5 7V6m5 10V3"/>',
  price: '<path d="M4 18h16M6 15l4-7 4 4 4-9"/><circle cx="6" cy="15" r="1"/>',
  evidence: '<path d="M7 3h8l4 4v14H7zM14 3v5h5M10 11h6m-6 4h6"/>',
  angle: '<path d="m9 5 7 7-7 7"/>',
  ext: '<path d="M13 4h7v7m0-7L10 14m-1-8H5a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-4"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3 2"/>',
  note: '<path d="M6 4h10l3 3v13H6zM9 10h7m-7 4h5"/>',
  plus: '<path d="M12 5v14m-7-7h14"/>',
  calendar: '<rect x="3.5" y="5.5" width="17" height="15" rx="2"/><path d="M7 3v5m10-5v5m-13.5 2.5h17"/>',
  verify: '<path d="M4 5h15l-6 6v8l-3 2V11z"/>',
  network: '<path d="m3 13 4 4 8-9m1 8h5m-2.5-2.5v5"/>',
  refresh: '<path d="M20 7v5h-5M4 17v-5h5m9.7-.8a7 7 0 0 0-11.9-5m-1.5 6.6a7 7 0 0 0 11.9 5"/>',
  history: '<path d="M4 5v5h5M5 10a8 8 0 1 1 .3 5m6.7-8v5l3 2"/>',
  split: '<path d="M12 3v9L6 18m6-6 6 6M3 18h5v-5m13 5h-5v-5"/>',
  journal: '<path d="M5 4h12a2 2 0 0 1 2 2v14H7a2 2 0 0 1-2-2zM8 4v13m3-9h5m-5 4h4"/>',
  wallet:
    '<path d="M4 7h14V4L5 5a2 2 0 0 0-1 2v11a2 2 0 0 0 2 2h14V7H5m15 4h-5v5h5"/><circle cx="17" cy="13.5" r=".6"/>',
  activity: '<path d="M2 12h5l2-6 4 13 3-9 2 2h4"/>',
  chart: '<path d="M4 4v15h16M7 15l4-4 3 2 5-6"/>',
  layer: '<path d="m3 8 9-5 9 5-9 5zM4 12l8 4.5 8-4.5M4 16l8 4.5 8-4.5"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11m-15-12h.1m-.1 6h.1m-.1 6h.1"/>',
  source: '<path d="M3 6c3-1 6-1 9 1 3-2 6-2 9-1v13c-3-1-6-1-9 1-3-2-6-2-9-1zM12 7v13"/>',
  target: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>',
};
export function icon(name, extra = '') {
  return (
    '<svg class="icon ' +
    extra +
    '" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">' +
    (iconPaths[
      { cognition: 'map', decision: 'portfolio', learning: 'journal', validation: 'chart' }[name] || name
    ] || '') +
    '</svg>'
  );
}
export function esc(value) {
  return String(researchText(value) ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
}
export function number(value) {
  if (value == null || typeof value === 'boolean' || (typeof value === 'string' && !value.trim()))
    return null;
  const n = Number(value);
  if (Number.isFinite(n)) {
    return n;
  }
  return null;
}
export function fmt(value, digits = 2) {
  const n = number(value);
  if (n == null) return uiText("Unavailable");
  return n.toLocaleString(locale, {
    maximumFractionDigits: Math.min(20, Math.max(0, Number.isFinite(+digits) ? +digits : 2)),
  });
}
export function displayDate(value) {
  if (!value) return uiText("Date unverified");
  const raw = String(value);
  const m = raw.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (m) {
    return m[1] + '.' + m[2] + '.' + m[3];
  }
  return raw;
}
export function safeURL(value) {
  if (!value) return '';
  try {
    const parsed = new URL(value);
    if (parsed.protocol === 'https:' && !parsed.username && !parsed.password) {
      return parsed.href;
    }
    return '';
  } catch {
    return '';
  }
}
function sourceLink(url, title = uiText("View original source")) {
  const href = safeURL(url);
  return href
    ? '<a class="wb-source-link" href="' +
        esc(href) +
        '" target="_blank" rel="noopener noreferrer">' +
        esc(title) +
        icon('ext') +
        '</a>'
    : '';
}
function originalLinks(source = {}, provenance = {}) {
  const checked = new Set();
  const links = [
    [provenance.url || source.url, uiText("View original source")],
    [source.ir_url || provenance.via_url, uiText("Apple investor relations filings")],
    [source.ir_package_url, uiText("Official XBRL package")],
  ].flatMap(([raw, label]) => {
    const url = safeURL(raw);
    if (!url || checked.has(url)) return [];
    checked.add(url);
    return [sourceLink(url, label)];
  });
  return links.length ? '<div class="wb-original-links">' + links.join('') + '</div>' : '';
}
let csrf = '',
  signedIn = false,
  state = null,
  route = 'overview',
  renderId = 0,
  sessionEpoch = 0,
  stateRequest = 0,
  taskTimer = 0,
  toastTimer = 0;
function pathKey(value = location.hash.slice(1)) {
  const key = aliases[value] || value;
  if (routes.includes(key) || Object.hasOwn(subpages, key)) {
    return key;
  }
  return 'overview';
}
function selectedRoute() { return pathKey().split('/')[0]; }
const cookiePanel = document.getElementById('cookie-settings');
const cookieChoices = document.getElementById('cookie-preferences');
const cookieCustomize = cookiePanel?.querySelector('[data-cookie-customize]');
const rememberView = cookiePanel?.querySelector('[data-remember-view]');
const cookieConsentKey = 'investment.cookieConsent';
const workspaceViewKey = 'investment.workspaceView';
let cookieTrigger;
function readPreference(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}
let cookieConsent = readPreference(cookieConsentKey);
function saveWorkspaceView(key) {
  if (cookieConsent === 'all') {
    try { localStorage.setItem(workspaceViewKey, key); } catch {}
  }
}
function setCookieChoice(choice) {
  cookieConsent = choice;
  try {
    localStorage.setItem(cookieConsentKey, choice);
    if (choice === 'necessary') {
      localStorage.removeItem(workspaceViewKey);
      localStorage.removeItem('investment.language');
    } else {
      localStorage.setItem('investment.language', locale === 'zh-CN' ? 'zh' : 'en');
    }
  } catch {}
  if (signedIn) saveWorkspaceView(pathKey());
  cookiePanel.hidden = true;
  cookieTrigger?.focus({preventScroll: true});
  cookieTrigger = null;
}
function showCookieSettings(trigger) {
  cookieTrigger = trigger;
  rememberView.checked = cookieConsent === 'all';
  cookieChoices.hidden = true;
  cookieCustomize.setAttribute('aria-expanded', 'false');
  cookiePanel.hidden = false;
  if (trigger) cookiePanel.querySelector('[data-cookie-choice]').focus({preventScroll: true});
}
if (cookiePanel) {
  if (cookieConsent !== 'all' && cookieConsent !== 'necessary') showCookieSettings();
  cookiePanel.querySelectorAll('[data-cookie-choice]').forEach(button => {
    button.addEventListener('click', () => setCookieChoice(button.dataset.cookieChoice));
  });
  cookieCustomize.addEventListener('click', () => {
    cookieChoices.hidden = !cookieChoices.hidden;
    cookieCustomize.setAttribute('aria-expanded', String(!cookieChoices.hidden));
  });
  cookiePanel.querySelector('[data-cookie-save]').addEventListener('click', () => {
    setCookieChoice(rememberView.checked ? 'all' : 'necessary');
  });
  document.addEventListener('click', event => {
    const trigger = event.target.closest?.('[data-cookie-settings]');
    if (trigger) showCookieSettings(trigger);
  });
}
function brand(asLink = true) {
  const inside =
    `<img src="/static/mark.svg" alt="" width="36" height="36"><span><span class="brand-word" lang="en">Investment</span><span class="brand-sub">${uiText("Private investment research")}</span></span>`;
  return asLink
    ? `<a class="brand" href="#overview" aria-label="${uiText("Investment overview")}">` + inside + '</a>'
    : '<div class="brand">' + inside + '</div>';
}
function notify(message) {
  if (!signedIn || !guard.hidden) return;
  clearTimeout(toastTimer);
  toast.textContent = String(message || '');
  toast.hidden = false;
  toastTimer = setTimeout(() => {
    toast.hidden = true;
  }, 4200);
}
function closeDetail() {
  if (!dialog.hasAttribute('open')) return;
  if (typeof dialog.close === 'function') dialog.close();
  else {dialog.removeAttribute('open');drawer.replaceChildren();}
}
function openDetail(title, html) {
  if (!signedIn || !guard.hidden) {
    const inactive = document.createElement('div');
    inactive.innerHTML = html;
    return inactive;
  }
  document.getElementById('detail-title').textContent = title;
  drawer.innerHTML = html;
  drawer.scrollTop = 0;
  if (!dialog.open) {
    if (typeof dialog.showModal === 'function') dialog.showModal();
    else dialog.setAttribute('open', '');
  }
  document.getElementById('close-detail').focus({ preventScroll: true });
  return drawer;
}
document.getElementById('close-detail').addEventListener('click', closeDetail);
dialog.addEventListener('close', () => {
  if (!dialog.open) drawer.replaceChildren();
});
dialog.addEventListener('click', (e) => {
  if (e.target !== dialog) return;
  const b = dialog.getBoundingClientRect();
  if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) closeDetail();
});
const SESSION_TIMEOUT = 8000;
const DATA_TIMEOUT = 20000;
const MODULE_TIMEOUT = 12000;
const guard = document.getElementById('session-guard');
// Capture only the static markup. Live password and autofill values are never copied.
const loginTemplate = document.createElement('template');
loginTemplate.innerHTML = app.innerHTML;
let entry = '', verified = false, owner = '', sessionClock = null, expiryTimer = 0;
let authRevision = 0, checking = null, opening = null, authChanging = false, pendingTabChange = false;
const transportElapsed = Symbol('transportElapsed');
let sessionChannel;
try {
  if (typeof BroadcastChannel === 'function') sessionChannel = new BroadcastChannel('investment-session');
} catch { /* Browsers that disable channels still recheck on visibility and focus. */ }

function updateConnectionDisplay() {
  for (const label of app.querySelectorAll('[data-entry]')) {
    const text = entry ? `${uiText("Connected to server")} ${entry}` : uiText("Connection unconfirmed");
    if (label.textContent !== text) label.textContent = text;
    label.toggleAttribute('data-connected', Boolean(entry));
    if (entry === '1') {
      label.title = uiText("This response came through Alibaba Cloud");
    } else if (entry === '2') {
      label.title = uiText("This response came through AWS");
    } else if (entry === '4') {
      label.title = uiText("This response came through WeaselCloud");
    } else {
      label.title = uiText("Server identity unconfirmed");
    }
  }
  for (const label of app.querySelectorAll('[data-session-phase]')) {
    if (signedIn) {
      label.textContent = uiText("Signed in");
    } else if (verified) {
      label.textContent = uiText("Signed out");
    } else {
      label.textContent = uiText("Checking session");
    }
  }
  const label = app.querySelector('[data-expiry]');
  if (!label) return;
  if (!sessionClock) {
    label.textContent = uiText("Session expiry unknown");
    label.removeAttribute('datetime');
    label.title = uiText("Waiting for the server to report the expiry time");
    return;
  }
  const t = new Date(sessionClock.end);
  const pad = n => String(n).padStart(2, '0');
  const offset = -t.getTimezoneOffset();
  const zone = 'UTC' + (offset < 0 ? '−' : '+') + pad(Math.floor(Math.abs(offset) / 60)) + ':' + pad(Math.abs(offset) % 60);
  const time = t.getFullYear() + '.' + pad(t.getMonth() + 1) + '.' + pad(t.getDate()) + ' ' +
    pad(t.getHours()) + ':' + pad(t.getMinutes()) + ':' + pad(t.getSeconds());
  label.dateTime = t.toISOString();
  label.textContent = `${uiText("Session expires")} ` + time + ' ' + zone;
  let localZone = zone;
  try { localZone = Intl.DateTimeFormat().resolvedOptions().timeZone || zone; } catch {}
  label.title = `${uiText("Local time zone")} ` + localZone + ` ${uiText("· Server expiry in UTC")} ` + t.toISOString();
}
function monotonicTime() {
  return typeof globalThis.performance?.now === 'function' ? performance.now() : Date.now();
}
function clockRemaining() {
  if (!sessionClock) return null;
  // Monotonic time protects against wall-clock changes. Wall time also advances during device sleep.
  const elapsed = Math.max(0, monotonicTime() - sessionClock.monotonic, Date.now() - sessionClock.wall);
  return sessionClock.duration - elapsed;
}
function authoritativeTime(value) {
  if (typeof value !== 'string' || !/(?:Z|[+-]\d{2}:\d{2})$/i.test(value)) return NaN;
  return Date.parse(value);
}
function setSessionClock(data) {
  clearTimeout(expiryTimer);
  const end = authoritativeTime(data.expires_at);
  const serverTime = authoritativeTime(data.server_time);
  if (Number.isFinite(end) && Number.isFinite(serverTime)) {
    sessionClock = {
      end,
      duration: end - serverTime - (data[transportElapsed] || 0),
      monotonic: monotonicTime(),
      wall: Date.now(),
    };
  } else {
    sessionClock = null;
  }
  // An older authenticated server may lack timing metadata during a rolling release.
  const waitMs = sessionClock ? Math.max(250, Math.min(2147483000, sessionClock.duration)) : 60000;
  expiryTimer = setTimeout(
    () => synchronize({ protect: true, deadline: sessionClock != null }),
    waitMs,
  );
}
function maskWorkspace(message, clearPrivate = false) {
  if (!signedIn) return;
  closeDetail();
  toast.hidden = true;
  if (clearPrivate) {
    // The server-supplied expiry has been reached. Discard the rendered copy even if revalidation is offline.
    clearTimeout(taskTimer);
    sessionEpoch++; stateRequest++; renderId++;
    state = null; opening = null;
    app.replaceChildren();
    drawer.replaceChildren();
    toast.textContent = '';
  }
  app.hidden = true;
  guard.hidden = false;
  guard.querySelector('[data-guard-message]').textContent = message || uiText("Verifying the session with the server.");
}
function unmaskWorkspace() {
  guard.hidden = true;
  app.hidden = false;
}
function bootMessage(message = '') {
  const help = app.querySelector('[data-boot-help]');
  if (!help) return;
  help.hidden = !message;
  help.querySelector('[data-boot-status]').textContent = message;
  help.querySelector('[data-session-retry]').hidden = !message;
}
function withDeadline(promise, limit, message, onTimeout) {
  let timer;
  const deadline = new Promise((_, reject) => {
    timer = setTimeout(() => {
      reject(new Error(message));
      onTimeout?.();
    }, limit);
  });
  return Promise.race([promise, deadline]).finally(() => clearTimeout(timer));
}
async function readJson(path, body) {
  const url = new URL(path, location.origin);
  if (url.origin !== location.origin || !url.pathname.startsWith('/api/')) throw new Error(uiText("Invalid API URL"));
  if (typeof fetch !== 'function') throw new Error(uiText("This browser cannot reach the API. Reload in a browser that supports Fetch."));
  const controller = typeof AbortController === 'function' ? new AbortController() : null;
  const authRequest = path === '/api/session' || path === '/api/login';
  const started = monotonicTime();
  const request = (async () => {
    let response;
    try {
      response = await fetch(url, {
        method: body === undefined ? 'GET' : 'POST',
        headers: body === undefined ? {Accept: 'application/json'} :
          {Accept: 'application/json', 'Content-Type': 'application/json', 'X-CSRF-Token': csrf},
        credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal: controller?.signal,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      entry = '';
      updateConnectionDisplay();
      throw new Error(uiText("Connection failed. Check your network and try again."));
    }
    const declaredEntry = response.headers.get('X-Investment-Entry');
    entry = response.status < 500 && (['1', '2', '4'].includes(declaredEntry)) ? declaredEntry : '';
    updateConnectionDisplay();
    let data;
    try { data = await response.json(); } catch {
      if (response.ok) throw new Error(uiText("Could not read the response. Please reconnect."));
    }
    if (!response.ok) {
      const error = new Error(typeof data?.error === 'string' ? data.error :
        typeof data?.message === 'string' ? data.message :
        response.status === 429 ? uiText("Too many requests. Try again later.") : `${uiText("Request failed (HTTP")} ` + response.status + uiText(').'));
      error.httpStatus = response.status;
      error.csrfExpired = data?.error === 'Session verification expired. Reload the page.' ||
        data?.error === '会话验证失效，请刷新页面';
      error.message = uiText(researchText(error.message));
      throw error;
    }
    if (!data || typeof data !== 'object') throw new Error(uiText("The server response was incomplete. Please reconnect."));
    if (authRequest) data[transportElapsed] = Math.max(0, monotonicTime() - started);
    return data;
  })();
  const mutates = body !== undefined && !['/api/session','/api/login','/api/valuation','/api/backtest'].includes(path);
  const timeoutMessage = mutates ? uiText("The request timed out. Reload the records to check whether it succeeded.") : uiText("The server timed out. Please reconnect.");
  return withDeadline(request, authRequest ? SESSION_TIMEOUT : DATA_TIMEOUT, timeoutMessage, () => controller?.abort());
}
function forgetPendingCheck() {
  authRevision++;
  checking = null;
}
function acceptSession(data) {
  if (typeof data.authenticated !== 'boolean') throw new Error(uiText("Could not verify your session. Reconnect to try again."));
  if (!data.authenticated) {
    verified = true;
    if (signedIn) showLogin(uiText("Your session ended. Sign in again."));
    else {
      document.title = uiText("Sign in · Investment");
      updateConnectionDisplay();
      bootMessage();
    }
    return false;
  }
  if (typeof data.csrf !== 'string' || !data.csrf) throw new Error(uiText("The server returned an incomplete session. Please try again."));
  if (csrf !== data.csrf) sessionEpoch++;
  if (owner && owner !== data.username) {
    state = null;
    renderId++;
    maskWorkspace(uiText("Loading research for this account."));
  }
  signedIn = true;
  verified = true;
  owner = data.username || '';
  csrf = data.csrf;
  setSessionClock(data);
  updateConnectionDisplay();
  return true;
}
function readSession() {
  if (checking) return checking;
  const revision = authRevision;
  const current = readJson('/api/session').then(data => {
    if (revision !== authRevision) return signedIn;
    return acceptSession(data);
  }).finally(() => { if (checking === current) checking = null; });
  checking = current;
  return current;
}
async function api(path, body) {
  const previousOwner = owner;
  try { return await readJson(path, body); } catch (error) {
    const csrfRejected = error.httpStatus === 403 && error.csrfExpired;
    if ((!csrfRejected && error.httpStatus !== 401) || !signedIn || path === '/api/login' || path === '/api/session') throw error;
    // Both errors are returned before the server starts the operation. A newly rotated tab cookie can be retried once.
    if (error.httpStatus === 401) maskWorkspace(uiText("Checking your session."));
    if (!await readSession() || (previousOwner && owner !== previousOwner)) throw error;
    const result = await readJson(path, body);
    if (signedIn && state) unmaskWorkspace();
    return result;
  }
}
function showLogin(message = '') {
  sessionEpoch++;
  stateRequest++;
  renderId++;
  clearTimeout(expiryTimer);
  clearTimeout(taskTimer);
  clearTimeout(toastTimer);
  csrf = ''; owner = ''; sessionClock = null; signedIn = false; state = null; opening = null;
  closeDetail();
  drawer.replaceChildren();
  toast.textContent = '';
  toast.hidden = true;
  unmaskWorkspace();
  document.title = uiText("Sign in · Investment");
  app.replaceChildren(loginTemplate.content.cloneNode(true));
  bindLogin();
  if (message) app.querySelector('.form-msg').textContent = message;
  updateConnectionDisplay();
}
function announceSessionChange() {
  try { sessionChannel?.postMessage('changed'); } catch {}
}
function finishAuthChange() {
  authChanging = false;
  if (!pendingTabChange) return;
  pendingTabChange = false;
  forgetPendingCheck();
  synchronize({protect: signedIn});
}
function bindLogin() {
  const form = app.querySelector('#login-form');
  if (!form || form.dataset.bound === '1') return;
  form.dataset.bound = '1';
  bindForm(form, async values => {
    authChanging = true;
    forgetPendingCheck();
    try {
      const data = await readJson('/api/login', {username: String(values.username).trim(), password: values.password});
      if (!acceptSession(data)) throw new Error(uiText("Could not start a session. Please try again."));
      form.elements.password.value = '';
      announceSessionChange();
      maskWorkspace(uiText("Signed in. Loading your research workspace."));
      try { await enterWorkspace(); }
      catch (err) { if (signedIn) maskWorkspace(err.message + ` ${uiText("Verify your session again to load the page.")}`); }
    } finally { finishAuthChange(); }
  });
  app.querySelector('[data-session-retry]').onclick = () => synchronize();
  if (typeof fetch !== 'function' || typeof FormData !== 'function' || typeof URL !== 'function' || typeof Object.fromEntries !== 'function') {
    const help = app.querySelector('[data-boot-help]');
    help.hidden = false;
    help.querySelector('[data-boot-status]').textContent = uiText("Update your browser and reload to use secure sign-in.");
    return;
  }
  form.querySelector('fieldset').disabled = false;
  bootMessage();
}
async function synchronize({protect = false, deadline = false} = {}) {
  if (authChanging) return;
  const left = clockRemaining();
  const required = protect || (signedIn && (left == null || left <= 0 || !guard.hidden));
  if (required && signedIn) maskWorkspace(uiText("Verifying the session with the server."), deadline || (left != null && left <= 0));
  try {
    if (!await readSession() || authChanging) return;
    if (!state || !app.querySelector('.site-header')) await enterWorkspace();
    if (signedIn && state) unmaskWorkspace();
  } catch (error) {
    if (authChanging) return;
    if (signedIn && (required || !state)) maskWorkspace(error.message + ` ${uiText("Verify your session again to continue.")}`);
    else if (!signedIn) bootMessage(error.message);
  }
}
function bindForm(form, callback) {
  if (!form) return;
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (form.dataset.busy === '1') return;
    const msg = form.querySelector('.form-msg'),
      btn = form.querySelector('[type=submit]');
    let values;
    try {values = Object.fromEntries(new FormData(form));}
    catch {
      if (msg) msg.textContent = uiText("Your browser could not read the form. Reload or update your browser.");
      return;
    }
    form.dataset.busy = '1';
    form.setAttribute('aria-busy', 'true');
    if (btn) btn.disabled = true;
    if (msg) msg.textContent = '';
    try {
      await callback(values, form);
    } catch (error) {
      if (msg) msg.textContent = String(error.message || error);
      else notify(error.message || error);
    } finally {
      delete form.dataset.busy;
      form.removeAttribute('aria-busy');
      if (btn) btn.disabled = false;
    }
  });
}
function shell() {
  const demo =
    state?.demo === true ||
    ['demo', 'demonstration', '演示', '演示数据', '演示模式'].includes(
      String(state?.company?.data_mode || '').toLowerCase(),
    );
  const modeBanner = demo
    ? `<div class="wb-demo-banner" role="status">${uiText("Demo mode · Showing sample data")}</div>`
    : '';
  app.innerHTML =
    '<header class="site-header"><div class="header-inner">' +
    brand() +
    `<nav class="top-nav" aria-label="${uiText("Main navigation")}">` +
    routes
      .map(
        (key) =>
          '<a class="nav-item" href="#' +
          key +
          '" data-route="' +
          key +
          '">' +
          icon(key) +
          '<span>' +
          routeLabels[key] +
          '</span></a>',
      )
      .join('') +
    `</nav><div class="header-tools"><div class="wb-session-meta"><span class="wb-entry-name" data-entry role="status">${uiText("Connection unconfirmed")}</span><time class="wb-expiry" data-expiry>${uiText("Session expiry unknown")}</time></div><button class="icon-btn" type="button" data-action="logout" aria-label="${uiText("Sign out")}" title="${uiText("Sign out")}">` +
    icon('logout') +
    '</button></div></div></header>' +
    modeBanner +
    '<main id="main" class="page-main" tabindex="-1"></main><footer class="wb-foot"><span>' +
    icon('journal') +
    `${uiText("Investment · Private research")}</span>${languageButton()}<button class="text-btn" type="button" data-cookie-settings>${uiText("Cookie settings")}</button><span>` +
    icon('lock') +
    `${uiText("Research and simulation only. No live trades.")}</span></footer>`;
  updateConnectionDisplay();
  app.querySelector('[data-action=logout]').addEventListener('click', async (e) => {
    e.currentTarget.disabled = true;
    authChanging = true;
    forgetPendingCheck();
    try {
      await api('/api/logout', {});
      verified = true;
      showLogin();
      announceSessionChange();
    } catch (err) {
      notify(err.message);
      const b = app.querySelector('[data-action=logout]');
      if (b) b.disabled = false;
    } finally { finishAuthChange(); }
  });
}
function enterWorkspace() {
  if (opening?.epoch === sessionEpoch) return opening.promise;
  const entryEpoch = sessionEpoch;
  const promise = openWorkspace().then(() => {
    if (signedIn && state) unmaskWorkspace();
  }).finally(() => { if (opening?.promise === promise) opening = null; });
  opening = {epoch: entryEpoch, promise};
  return promise;
}
async function openWorkspace() {
  const epoch = sessionEpoch;
  const next = await api('/api/workspace');
  if (epoch !== sessionEpoch || !signedIn) return;
  state = next;
  shell();
  if (!location.hash && cookieConsent === 'all') {
    const preferred = readPreference(workspaceViewKey);
    if (preferred && pathKey(preferred) === preferred) history.replaceState(null, '', '#' + preferred);
  }
  if (location.hash && location.hash !== '#main' && location.hash.slice(1) !== pathKey()) history.replaceState(null, '', '#' + pathKey());
  route = selectedRoute();
  await renderPage();
  schedulePoll();
}
async function reload() {
  const serial = ++stateRequest,
    epoch = sessionEpoch;
  const next = await api('/api/workspace');
  if (!signedIn || epoch !== sessionEpoch || serial !== stateRequest) return state;
  state = next;
  await renderPage();
  schedulePoll();
  return state;
}
function navigate(key) {
  key = pathKey(key);
  closeDetail();
  if (location.hash.slice(1) === key) {
    if (route !== key) switchRoute();
    else if (signedIn) renderPage();
  } else location.hash = key;
}
function switchRoute() {
  if (!signedIn || !state || location.hash === '#main') return;
  const key = pathKey();
  if (location.hash.slice(1) !== key) history.replaceState(null, '', '#' + key);
  saveWorkspaceView(key);
  closeDetail();
  route = selectedRoute();
  renderPage();
  window.scrollTo(0, 0);
  app.querySelector('#main')?.focus({ preventScroll: true });
}
window.addEventListener('hashchange', switchRoute);
function context(root) {
  return {
    root,
    state,
    api,
    reload,
    openDetail,
    closeDetail,
    showNumber, showJob, showHypothesisForm,
    notify,
    navigate,
    esc,
    fmt,
    safeURL,
    displayDate,
    number,
    sourceLink,
    icon,
    bindForm,
  };
}
async function renderPage() {
  const root = app.querySelector('#main'),
    serial = ++renderId;
  if (!root || !state) return;
  const key = route;
  document.title = routeLabels[key] + ' · Investment';
  app.querySelectorAll('[data-route]').forEach((a) => {
    if (a.dataset.route === key) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  root.setAttribute('aria-busy', 'true');
  try {
    const ctx = context(root);
    const detail = subpages[pathKey()];
    if (detail) {
      const [research, data] = await Promise.all([
        withDeadline(import('./research.js'), MODULE_TIMEOUT, uiText("Research tools timed out.")), api('/api/state')
      ]);
      if (serial !== renderId || !signedIn) return;
      root.innerHTML = '<div class="iw-back"><a href="#' + key + `">${uiText("← Back")}` + routeLabels[key] + '</a></div><div data-research-detail></div>';
      const inner = {...ctx, root: root.querySelector('[data-research-detail]'), state:data,
        showNumber: (row, k) => showNumber(row, k, data.company)};
      await ({company:research.renderCompany, map:research.renderMap, lab:research.renderLab})[detail](inner);
    } else {
      const m = await withDeadline(import('./workbench.js'), MODULE_TIMEOUT, uiText("Workspace module timed out."));
      if (serial === renderId && signedIn) await m.renderWorkbench(ctx, key);
    }
  } catch (error) {
    if (serial !== renderId) return;
    root.innerHTML =
      `<section class="wb-retry panel"><h1>${uiText("Page temporarily unavailable")}</h1><p class="muted">` +
      esc(error.message || uiText("Could not load data")) +
      `</p><div class="wb-p-actions"><button type="button" class="btn btn-primary" data-retry-page>${uiText("Retry page")}</button><button type="button" class="btn" data-reload>${uiText("Reload app")}</button></div></section>`;
    root.querySelector('[data-retry-page]').addEventListener('click', () => reload().catch((e) => notify(e.message)));
  } finally {
    if (serial === renderId) root.removeAttribute('aria-busy');
  }
}
const jobLabels = {
  queued: uiText("Queued"),
  running: uiText("Running"),
  done: uiText("Complete"),
  failed: uiText("Failed"),
  cancelled: uiText("Cancelled"),
  partial: uiText("Partially complete"),
  pending: uiText("Pending"),
  skipped: uiText("Not run"),
  completed: uiText("Complete"),
  waiting: uiText("Incomplete"),
  active: uiText("Running"),
  in_progress: uiText("In progress"),
};
function jobStatus(v) {
  return jobLabels[v] || v || uiText("Unverified");
}
const asArray = (v) => (Array.isArray(v) ? v : []);
function showNumber(row, key, c = {}) {
  const d = c.definitions?.[key] || {},
    p = row?.provenance?.[key] || {},
    s = c.sources?.[p.source_id || row?.source_id] || {};
  const value = row?.values?.[key],
    title = d.label || key;
  const unit = d.unit || '',
    num = number(value);
  const components = Array.isArray(p.components)
    ? p.components
    : typeof p.components === 'object' && p.components
      ? Object.entries(p.components).map(([k, v]) => ({ label: k, value: v }))
      : [];
  const sourcePeriod = d.period_type === '财年末'
    ? displayDate(row?.end) + ` ${uiText("Fiscal year end")}`
    : displayDate(row?.start) + ' – ' + displayDate(row?.end);
  const verification = [
    [uiText("Verification method"), p.verification],
    [uiText("Filing channel"), s.document_provider],
    [uiText("IR verification time"), s.ir_checked_at],
  ].filter(([, value]) => value).map(([label, value]) => '<dt>' + label + '</dt><dd>' + esc(value) + '</dd>').join('');
  const componentRows = components.map((part) => {
    if (typeof part === 'string' && c.definitions?.[part]) {
      const definition = c.definitions[part];
      return '<li><button class="text-btn" type="button" data-component="' + esc(part) + '">' + esc(definition.label) + ' · ' + esc(fmt(row.values?.[part])) + ' ' + esc(definition.unit || '') + '</button></li>';
    }
    if (typeof part === 'string') return '<li>' + esc(part) + '</li>';
    const label = part?.label || part?.tag || part?.name || uiText("Breakdown");
    const amount = part?.value == null ? '' : ' · ' + (number(part.value) == null ? String(part.value) : fmt(part.value));
    return '<li>' + esc(label + amount) + '</li>';
  }).join('');
  const panel = openDetail(
    title,
    '<div class="wb-detail-number"><strong>' +
      esc(num == null ? uiText("Missing data") : fmt(num)) +
      '</strong><small>' +
      esc(unit) +
      ' · ' +
      esc(row?.year ?? uiText("Period unverified")) +
      ` ${uiText("Fiscal year")}</small></div><dl class="wb-dl"><dt>${uiText("Reporting period")}</dt><dd>` +
      esc(sourcePeriod) +
      `</dd><dt>${uiText("Measurement basis")}</dt><dd>` +
      esc(d.method || d.description || uiText("Basis pending")) +
      `</dd><dt>${uiText("Data type")}</dt><dd>` +
      esc(d.kind || uiText("Financial disclosure")) +
      `</dd><dt>${uiText("Data source")}</dt><dd>` +
      esc(s.title || p.source_id || row?.source_id || uiText("Unverified")) +
      `</dd><dt>${uiText("Location in source")}</dt><dd>` +
      esc(p.locator || p.tag || s.locator || uiText("See original filing")) +
      `</dd><dt>${uiText("Disclosure date")}</dt><dd>` +
      esc(displayDate(s.filed_at || s.filed)) +
      `</dd><dt>${uiText("Data collection")}</dt><dd>` +
      esc(p.retrieved_at || s.retrieved_at || c.retrieved_at || uiText("Unverified")) +
      '</dd>' + verification + '</dl>' + originalLinks(s,p) +
      (componentRows ? `<h3>${uiText("Components")}</h3><ul>` + componentRows + '</ul>' : '') +
      (s.instance_sha256 ? `<details class="wb-details"><summary>${uiText("Verify file checksum")}</summary><p class="wb-meta">SHA-256 · ` + esc(s.instance_sha256) + '</p></details>' : ''),
  );
  panel.querySelectorAll('[data-component]').forEach((button) => {
    button.onclick = () => showNumber(row, button.dataset.component);
  });
}
function jobSources(job) {
  const items = asArray(job.items),
    draft = job.model_draft;
  return (
    (items.length
      ? `<h3>${uiText("Research findings")}</h3><div class="wb-list">` +
        items
          .map(
            (item) =>
              '<div class="wb-item"><div class="wb-item-main"><h3>' +
              esc(item.title || uiText("Source material")) +
              '</h3><p>' +
              esc(item.detail || '') +
              '</p><div class="wb-meta">' +
              esc(displayDate(item.date)) +
              '</div>' +
              sourceLink(item.url) +
              '</div></div>',
          )
          .join('') +
        '</div>'
      : '') +
    (draft
      ? `<h3>${uiText("Model hypotheses")}</h3><p class="wb-info warm">${uiText("Research draft awaiting manual review")}</p><p class="wb-preserve">` +
        esc(draft) +
        '</p>'
      : '')
  );
}
function showJob(id) {
  const j = asArray(state.jobs).find((v) => String(v.id) === String(id));
  if (!j) return;
  const b = openDetail(
    j.query || uiText("Research task"),
    '<span class="tag">' +
      esc(jobStatus(j.status)) +
      '</span><p>' +
      esc(j.message || uiText("Waiting for a task update.")) +
      `</p><dl class="wb-dl"><dt>${uiText("Created")}</dt><dd>` +
      esc(displayDate(j.created_at)) +
      `</dd><dt>${uiText("Updated")}</dt><dd>` +
      esc(displayDate(j.updated_at)) +
      `</dd><dt>${uiText("Attempts")}</dt><dd>` +
      esc(fmt(j.attempts ?? null, 0)) +
      '</dd></dl><div class="wb-list">' +
      asArray(j.steps)
        .map(
          (s) =>
            '<div class="wb-item"><div class="wb-item-main"><h3>' +
            esc(s.label || s.name) +
            '</h3><p>' +
            esc(jobStatus(s.status)) +
            '</p></div></div>',
        )
        .join('') +
      '</div>' +
      jobSources(j) +
      (['running', 'queued'].includes(j.status)
        ? `<button type="button" class="btn" id="cancel-job">${uiText("Cancel task")}</button>`
        : ''),
  );
  b.querySelector('#cancel-job')?.addEventListener('click', async (e) => {
    e.currentTarget.disabled = true;
    try {
      await api('/api/jobs/' + encodeURIComponent(j.id) + '/cancel', {});
      closeDetail();
      await reload();
      notify(uiText("Cancellation requested"));
    } catch (err) {
      notify(err.message);
      const btn = b.querySelector('#cancel-job');
      if (btn) btn.disabled = false;
    }
  });
}
function showHypothesisForm() {
  const name = 'Apple (AAPL)';
  const b = openDetail(
    uiText("Add research hypothesis"),
    `<p class="wb-small">${uiText("Add this hypothesis to")} ` +
      esc(name) +
      ` ${uiText("research. Saved versions keep their original content.")}</p><form class="wb-form"><label class="form-field">${uiText("Hypothesis title")}<input name="title" maxlength="160" required></label><label class="form-field">${uiText("Falsifiable claim")}<textarea name="claim" required maxlength="1500"></textarea></label><label class="form-field">${uiText("Evidence")}<textarea name="evidence" required maxlength="1800"></textarea></label><label class="form-field">${uiText("Counterevidence or what to look for")}<textarea name="counterevidence" required maxlength="1800"></textarea></label><label class="form-field">${uiText("Observable metric")}<input name="indicator" required maxlength="1000"></label><label class="form-field">${uiText("Review deadline")}<input name="deadline" type="date" required></label><label class="form-field">${uiText("Invalidation criteria")}<textarea name="invalidation" required maxlength="1000"></textarea></label><label class="form-field">${uiText("Original source URL")}<input name="source_url" type="url" placeholder="https://" required></label><p class="form-msg" role="alert"></p><button type="submit" class="btn btn-primary">${uiText("Save hypothesis")}</button></form>`,
  );
  bindForm(b.querySelector('form'), async (v) => {
    if (!safeURL(v.source_url)) throw new Error(uiText("Enter a valid HTTPS source URL."));
    await api('/api/hypotheses', v);
    closeDetail();
    await reload();
    notify(uiText("Testable hypothesis saved"));
  });
}
function schedulePoll() {
  clearTimeout(taskTimer);
  if (!signedIn || !asArray(state?.jobs).some(j => ['running','queued'].includes(j.status))) return;
  taskTimer = setTimeout(async () => {
    if (!signedIn) return;
    if (dialog.open || subpages[pathKey()] || document.activeElement?.matches('input,textarea,select')) {
      schedulePoll();
      return;
    }
    try { await reload(); }
    catch (error) { if (signedIn) { notify(error.message); schedulePoll(); } }
  }, 5000);
}
guard.querySelector('[data-guard-retry]').onclick = () => synchronize({protect: true});
document.addEventListener('click', e => {
  if (!e.target.closest?.('[data-reload]')) return;
  e.preventDefault();
  location.reload();
});
sessionChannel?.addEventListener('message', e => {
  if (e.data !== 'changed') return;
  if (authChanging) {pendingTabChange = true;return;}
  forgetPendingCheck();
  synchronize({protect: signedIn});
});
window.addEventListener('pagehide', () => {
  if (signedIn) {forgetPendingCheck();maskWorkspace(uiText("Verifying the resumed session."));}
});
window.addEventListener('pageshow', e => { if (e.persisted) synchronize({protect: true}); });
window.addEventListener('focus', () => { if (document.visibilityState === 'visible') synchronize(); });
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') synchronize();
});
window.addEventListener('online', () => synchronize({protect: signedIn && !guard.hidden}));
window.addEventListener('offline', () => {
  entry = '';
  updateConnectionDisplay();
});
bindLogin();
synchronize();
