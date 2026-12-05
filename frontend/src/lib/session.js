// Sessão que se renova sozinha nas telas fixas (Cozinha, Bar, Churrasqueira).
//
// Só esses perfis recebem `refresh_token` no login (backend: kiosk_sessions.py).
// O token de acesso vale 12 h; uma hora antes de vencer ele é trocado por um par
// novo em POST /api/auth/refresh. Num 401, o interceptor da API tenta renovar
// antes de mandar para o login. Admin, caixa e garçom não têm refresh_token e
// continuam como antes.
import axios from 'axios';

const API_URL = `${process.env.REACT_APP_BACKEND_URL}/api`;
export const REFRESH_KEY = 'refresh_token';
const RENEW_BEFORE_MS = 60 * 60 * 1000; // renova 1 h antes de vencer
const MIN_DELAY_MS = 30 * 1000;
const RETRY_MS = 60 * 1000; // falha de rede: tenta de novo em 1 min

const read = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
const write = (k, v) => { try { localStorage.setItem(k, v); } catch (_) { /* sem storage */ } };
const remove = (k) => { try { localStorage.removeItem(k); } catch (_) { /* sem storage */ } };

export const hasRefreshToken = () => !!read(REFRESH_KEY);

export function saveSession({ access_token, refresh_token, user }) {
  if (access_token) write('token', access_token);
  if (refresh_token) write(REFRESH_KEY, refresh_token);
  else remove(REFRESH_KEY);
  if (user) write('user', JSON.stringify(user));
}

export function clearSession() {
  remove('token');
  remove('user');
  remove(REFRESH_KEY);
}

// Vencimento do token de acesso (ms), lido do próprio JWT. null se não der.
export function tokenExpiresAt(token = read('token')) {
  try {
    const payload = JSON.parse(atob(String(token).split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
    return typeof payload.exp === 'number' ? payload.exp * 1000 : null;
  } catch (_) {
    return null;
  }
}

// Uma renovação por vez: várias requisições com 401 esperam a mesma.
let inflight = null;
export function refreshSession() {
  const refresh_token = read(REFRESH_KEY);
  if (!refresh_token) return Promise.reject(new Error('sem refresh_token'));
  if (!inflight) {
    inflight = axios
      .post(`${API_URL}/auth/refresh`, { refresh_token }, { timeout: 15000 })
      .then(({ data }) => {
        saveSession(data);
        listeners.forEach((fn) => { try { fn(data); } catch (_) { /* ignora */ } });
        return data;
      })
      .catch((err) => {
        // 401: sessão derrubada ou vencida; a próxima tela é o login.
        if (err?.response?.status === 401) clearSession();
        throw err;
      })
      .finally(() => { inflight = null; });
  }
  return inflight;
}

const listeners = new Set();
export function onSessionRefreshed(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

// Agenda a renovação antes do vencimento e confere de novo ao voltar à aba
// (o timer não anda com o computador hibernado). Devolve a função que para tudo.
export function startAutoRefresh({ onExpired } = {}) {
  let timer = null;
  let stopped = false;

  const schedule = (delay) => {
    clearTimeout(timer);
    if (!stopped) timer = setTimeout(tick, Math.max(delay, MIN_DELAY_MS));
  };

  const tick = () => {
    if (stopped || !hasRefreshToken()) return;
    const exp = tokenExpiresAt();
    const wait = exp ? exp - RENEW_BEFORE_MS - Date.now() : 0;
    if (wait > 0) {
      schedule(wait);
      return;
    }
    refreshSession()
      .then(() => schedule(RENEW_BEFORE_MS))
      .catch((err) => {
        if (err?.response?.status === 401) {
          if (onExpired) onExpired();
        } else {
          schedule(RETRY_MS); // sem rede: tenta de novo
        }
      });
  };

  const onVisible = () => {
    if (document.visibilityState === 'visible') tick();
  };
  document.addEventListener('visibilitychange', onVisible);
  window.addEventListener('online', tick);
  tick();

  return () => {
    stopped = true;
    clearTimeout(timer);
    document.removeEventListener('visibilitychange', onVisible);
    window.removeEventListener('online', tick);
  };
}
