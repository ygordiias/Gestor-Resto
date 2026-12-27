import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import WhatsAppPage, { formatPhone } from './WhatsAppPage';
import api from '../lib/api';

jest.mock('../lib/api', () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() } }));
jest.mock('../lib/socket', () => ({ __esModule: true, default: { on: jest.fn(), off: jest.fn() } }));
jest.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ user: global.__user }) }));
// Os componentes de ui usam o alias "@/", que o Jest do projeto não resolve.
jest.mock('../components/Layout', () => ({ children }) => <div>{children}</div>);
jest.mock('../components/ui/card', () => ({ Card: ({ children }) => <div>{children}</div>, CardContent: ({ children, ...p }) => <div {...p}>{children}</div> }));
jest.mock('../components/ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('../components/ui/input', () => ({ Input: p => <input {...p} /> }));
jest.mock('../components/ui/badge', () => ({ Badge: ({ children, ...p }) => <span {...p}>{children}</span> }));
jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const CONVERSAS = [
  { id: 'c1', wa_id: '5516999990000', nome_perfil: 'Ana', modo: 'humano', aguardando: true, nao_lidas: 2,
    simulada: true, janela_aberta: true },
  { id: 'c2', wa_id: '5516988880000', nome_perfil: null, modo: 'bot', aguardando: false, nao_lidas: 0,
    janela_aberta: false },
];
const MENSAGENS = [
  { id: 'm1', direcao: 'entrada', autor: 'cliente', texto: 'quero cancelar', at: '2026-12-08T20:00:00+00:00' },
  { id: 'm2', direcao: 'saida', autor: 'bot', texto: 'Vou chamar um atendente', status: 'simulada', at: '2026-12-08T20:00:01+00:00' },
];

let container;
let root;
beforeEach(() => {
  global.__user = { id: 'u-admin', role: 'admin' };
  api.get.mockImplementation(url => Promise.resolve({ data:
    url === '/whatsapp/status' ? { config: { ligado: false }, aguardando: 1, retencao_dias: 90 }
      : url === '/whatsapp/conversas' ? CONVERSAS : MENSAGENS }));
  api.post.mockResolvedValue({ data: { ...CONVERSAS[0], atendente_id: 'u-admin', aguardando: false } });
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  jest.clearAllMocks();
});

const q = id => container.querySelector(`[data-testid="${id}"]`);
const typeInto = (el, value) => {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  setter.call(el, value);
  el.dispatchEvent(new Event('input', { bubbles: true }));
};

test('formatPhone', () => {
  expect(formatPhone('5516999990000')).toBe('(16) 99999-0000');
  expect(formatPhone('1699990000')).toBe('(16) 9999-0000');
});

test('lista com quem espera, aviso de desligado e simulação para quem tem o Bot', async () => {
  global.__user = { id: 'u-admin', role: 'superadmin' }; // PR 3: simulação = código bot (superadmin)
  await act(async () => root.render(<WhatsAppPage />));
  expect(q('whatsapp-desligado').textContent).toContain('Use a simulação');
  expect(q('whatsapp-aguardando').textContent).toBe('1 esperando atendente');
  expect(q('conversa-c1').textContent).toContain('Esperando atendente');
  expect(q('conversa-c2').textContent).toContain('(16) 98888-0000');
  expect(q('whatsapp-simular')).not.toBeNull();
});

test('abrir conversa, assumir e responder', async () => {
  await act(async () => root.render(<WhatsAppPage />));
  await act(async () => q('conversa-c1').click());
  expect(q('whatsapp-mensagens').textContent).toContain('quero cancelar');
  expect(q('whatsapp-mensagens').textContent).toContain('simulada');
  await act(async () => q('whatsapp-assumir').click());
  expect(api.post).toHaveBeenCalledWith('/whatsapp/conversas/c1/assumir');
  act(() => typeInto(q('whatsapp-resposta'), 'Oi Ana'));
  await act(async () => q('whatsapp-enviar').click());
  expect(api.post).toHaveBeenCalledWith('/whatsapp/conversas/c1/responder', { texto: 'Oi Ana' });
});

test('fora da janela de 24 h: resposta bloqueada com aviso', async () => {
  await act(async () => root.render(<WhatsAppPage />));
  await act(async () => q('conversa-c2').click());
  expect(q('whatsapp-janela')).not.toBeNull();
  expect(q('whatsapp-resposta').disabled).toBe(true);
});

test('caixa não vê a simulação', async () => {
  global.__user = { id: 'u-caixa', role: 'cashier', codigos: ['caixa', 'atendimento'] };
  await act(async () => root.render(<WhatsAppPage />));
  expect(q('whatsapp-simular')).toBeNull();
  expect(q('whatsapp-desligado').textContent).not.toContain('simulação');
});

test('gerente também não vê a simulação (Bot só com o superadmin, PR 3)', async () => {
  global.__user = { id: 'u-ana', role: 'admin', codigos: ['caixa', 'atendimento', 'dashboard', 'usuarios'] };
  await act(async () => root.render(<WhatsAppPage />));
  expect(q('whatsapp-simular')).toBeNull();
});
