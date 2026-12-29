// Sessão que se renova sozinha, para todos os perfis (backend: kiosk_sessions.py).
//
// O token de acesso vale 12 h; uma hora antes de vencer ele é trocado por um par
// novo em POST /api/auth/refresh. Num 401, o interceptor da API tenta renovar
// antes de mandar para o login.
//
// Várias abas: só uma renova por vez (navigator.locks, ou uma trava no
// localStorage onde não houver). Quem chega depois relê o par que a outra
// gravou. Se o servidor recusar um token que outra aba já trocou, vale o par
// novo dela, e não o login. Quem entrou antes desta versão não tem
// refresh_token: entra de novo uma vez, quando o token atual vencer.
import axios from 'axios';
import { lojaNaRaiz } from './enderecoDaLoja';

const API_URL = `${process.env.REACT_APP_BACKEND_URL}/api`;
export const REFRESH_KEY = 'refresh_token';
const RENEW_BEFORE_MS = 60 * 60 * 1000; // renova 1 h antes de vencer
const MIN_DELAY_MS = 30 * 1000;
const RETRY_MS = 60 * 1000; // falha de rede: tenta de novo em 1 min
const LOCK_NAME = 'gestor-renovar-sessao';
const APARELHO_KEY = 'gestor-aparelho-fixo';
const LOCK_KEY = 'refresh_lock';
const LOCK_TTL_MS = 20 * 1000;

const read = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
const write = (k, v) => { try { localStorage.setItem(k, v); } catch (_) { /* sem storage */ } };
const remove = (k) => { try { localStorage.removeItem(k); } catch (_) { /* sem storage */ } };

export const hasRefreshToken = () => !!read(REFRESH_KEY);

export function saveSession({ access_token, refresh_token, user }) {
  if (access_token) write('token', access_token);
  if (refresh_token) write(REFRESH_KEY, refresh_token);
  else remove(REFRESH_KEY);
  if (user) write('user', JSON.stringify(user));
  // Marca o tablet fixo. Fica mesmo depois de clearSession: desconectado, ele
  // volta para /ativar. Uma pessoa que entrar nele apaga a marca.
  if (user) {
    if (user.is_device) write(APARELHO_KEY, '1');
    else remove(APARELHO_KEY);
  }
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

// Trava entre abas. Com navigator.locks o navegador garante; sem ele, uma
// marca no localStorage com validade curta (aba fechada no meio não trava).
const semTrava = (fn) => fn();
function comTrava(fn) {
  if (typeof navigator !== 'undefined' && navigator.locks?.request) {
    return navigator.locks.request(LOCK_NAME, fn);
  }
  const eu = `${Date.now()}-${Math.random()}`;
  const tentar = (restam) => {
    const atual = read(LOCK_KEY);
    const [quando] = String(atual || '').split('|');
    if (!atual || Date.now() - Number(quando) > LOCK_TTL_MS) {
      write(LOCK_KEY, `${Date.now()}|${eu}`);
      if (String(read(LOCK_KEY)).endsWith(`|${eu}`)) {
        return Promise.resolve().then(fn).finally(() => {
          if (String(read(LOCK_KEY)).endsWith(`|${eu}`)) remove(LOCK_KEY);
        });
      }
    }
    if (restam <= 0) return semTrava(fn);
    return new Promise((ok) => setTimeout(ok, 250)).then(() => tentar(restam - 1));
  };
  return tentar(Math.ceil(LOCK_TTL_MS / 250));
}

const sessaoAtual = () => ({
  access_token: read('token'),
  refresh_token: read(REFRESH_KEY),
  user: (() => { try { return JSON.parse(read('user')); } catch (_) { return null; } })(),
});

// Outra aba já renovou e o acesso gravado ainda está longe de vencer.
const outraAbaRenovou = (enviado) => {
  const agora = read(REFRESH_KEY);
  const exp = tokenExpiresAt();
  return !!agora && agora !== enviado && !!exp && exp - Date.now() > RENEW_BEFORE_MS;
};

const avisar = (data) => listeners.forEach((fn) => { try { fn(data); } catch (_) { /* ignora */ } });

// Uma renovação por vez nesta aba: várias requisições com 401 esperam a mesma.
let inflight = null;
export function refreshSession({ force = false } = {}) {
  if (!read(REFRESH_KEY)) return Promise.reject(new Error('sem refresh_token'));
  if (!inflight) {
    const visto = read(REFRESH_KEY);
    inflight = comTrava(() => {
      // Enquanto esperava a trava, outra aba pode ter renovado.
      if (!force && outraAbaRenovou(visto)) return sessaoAtual();
      const refresh_token = read(REFRESH_KEY);
      if (!refresh_token) throw new Error('sem refresh_token');
      return axios
        .post(`${API_URL}/auth/refresh`, { refresh_token }, { timeout: 15000 })
        .then(({ data }) => {
          saveSession(data);
          avisar(data);
          return data;
        })
        .catch((err) => {
          // 401: sessão derrubada ou vencida. Mas se outra aba trocou o token
          // nesse meio-tempo, vale o par novo dela.
          if (err?.response?.status === 401) {
            if (read(REFRESH_KEY) && read(REFRESH_KEY) !== refresh_token) return sessaoAtual();
            clearSession();
          }
          throw err;
        });
    }).finally(() => { inflight = null; });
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
  // Outra aba saiu (Sair, ou sessão derrubada): esta também sai.
  // Outra aba renovou: reagenda pelo vencimento novo.
  const onStorage = (e) => {
    if (e.key === 'token' && !e.newValue && !read('token')) {
      if (onExpired) onExpired();
    } else if (e.key === 'token' && e.newValue) {
      schedule(0);
    }
  };
  document.addEventListener('visibilitychange', onVisible);
  window.addEventListener('online', tick);
  window.addEventListener('storage', onStorage);
  tick();

  return () => {
    stopped = true;
    clearTimeout(timer);
    document.removeEventListener('visibilitychange', onVisible);
    window.removeEventListener('online', tick);
    window.removeEventListener('storage', onStorage);
  };
}

// Páginas do cliente: o domínio dele inteiro e, no da equipe, a loja (/pedir, e /cliente dos links antigos) e a carta do QR. Sessão
// vencida neste celular não pode levar o cliente, nem o app do EMAÚS instalado, para o login.
export const naPaginaDoCliente = () => lojaNaRaiz() || /^\/(pedir|cliente|carta)(\/|$)/i.test(window.location.pathname || '');

// Para onde vai quem perdeu a sessão: o aparelho fixo e os endereços /kds/*
// voltam para /ativar (código novo do superadmin), guardando a tela em que
// estavam; as pessoas, para /login.
export function paginaDeEntrada() {
  const path = window.location.pathname || '';
  if (/^\/kds\/[a-z]+$/.test(path)) return `/ativar?tela=${path}`;
  if (path === '/ativar') return path + window.location.search; // já está lá: não perde a tela
  return read(APARELHO_KEY) === '1' ? '/ativar' : '/login';
}

// As outras janelas do mesmo computador entram junto quando uma delas ativa o
// aparelho: o código é digitado uma vez só. Devolve a função que cancela.
export function aoAtivarEmOutraJanela(fn) {
  const onStorage = (e) => {
    if (e.key !== 'user' || !e.newValue) return;
    const { user, access_token } = sessaoAtual();
    if (user?.is_device && access_token) fn(user);
  };
  window.addEventListener('storage', onStorage);
  return () => window.removeEventListener('storage', onStorage);
}
