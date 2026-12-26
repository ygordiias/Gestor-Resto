import React from 'react';
import { createRoot } from 'react-dom/client';
import { act } from 'react';
import { codigoCompleto, formatarCodigo, haQuanto, rotaDoSetor, telasDoSetor } from '../lib/aparelhos';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const mockNavigate = jest.fn();
const mockAtivar = jest.fn();
const mockSair = jest.fn();
let mockUser = null;
const mockApi = { getAll: jest.fn(), create: jest.fn(), newCode: jest.fn(), revoke: jest.fn() };
let mockTela = '';
jest.mock('react-router-dom', () => ({
  useNavigate: () => mockNavigate, useSearchParams: () => [new URLSearchParams(mockTela)] }));
jest.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({ user: mockUser, ativarAparelho: mockAtivar, sairDoAparelho: mockSair }),
}));
jest.mock('../lib/api', () => ({ devicesAPI: mockApi }));
jest.mock('../components/Layout', () => ({ children }) => <div>{children}</div>);
jest.mock('../components/Logo', () => ({ Logo: () => null }));
jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock('../components/ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('../components/ui/input', () => ({ Input: (p) => <input {...p} /> }));
jest.mock('../components/ui/label', () => ({ Label: ({ children, htmlFor }) => <label htmlFor={htmlFor}>{children}</label> }));
jest.mock('../components/ui/badge', () => ({ Badge: ({ children }) => <span>{children}</span> }));
jest.mock('../components/ui/switch', () => ({ Switch: () => null }));
jest.mock('../components/ui/card', () => {
  const Passa = ({ children, className, ...p }) => <div {...p}>{children}</div>;
  return { Card: Passa, CardContent: Passa, CardHeader: Passa, CardTitle: Passa, CardDescription: Passa };
});
jest.mock('../components/ui/select', () => {
  const Passa = ({ children }) => <div>{children}</div>;
  return { Select: Passa, SelectContent: () => null, SelectItem: Passa, SelectTrigger: Passa, SelectValue: () => null };
});
jest.mock('../components/ui/dialog', () => {
  const Passa = ({ children }) => <div>{children}</div>;
  return { Dialog: ({ open, children }) => (open ? <div>{children}</div> : null), DialogContent: Passa,
    DialogHeader: Passa, DialogTitle: Passa, DialogDescription: Passa, DialogFooter: Passa };
});

const AtivarAparelhoPage = require('./AtivarAparelhoPage').default;
const AparelhosPage = require('./AparelhosPage').default;

let container;
let root;
beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  jest.clearAllMocks();
  mockTela = '';
  mockUser = null;
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
});
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const digitar = (el, valor) => {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  setter.call(el, valor);
  el.dispatchEvent(new Event('input', { bubbles: true }));
};

test('código: só letras e números, maiúsculas, com traço; 8 caracteres', () => {
  expect(formatarCodigo('ab cd-ef gh')).toBe('ABCD-EFGH');
  expect(formatarCodigo('abc')).toBe('ABC');
  expect(formatarCodigo('abcdefghijk')).toBe('ABCD-EFGH');
  expect(codigoCompleto('abcd-efg')).toBe(false);
  expect(codigoCompleto('abcdefgh')).toBe(true);
});

test('rota do setor e último uso', () => {
  expect(rotaDoSetor('grill')).toBe('/kds/grill');
  expect(rotaDoSetor('bar')).toBe('/kds/bar');
  // A Cozinha abre as duas visões; o Bar não abre a da Cozinha.
  expect(telasDoSetor('kitchen').map((t) => t.rota)).toEqual(['/kds/kitchen', '/kds/grill']);
  expect(rotaDoSetor('kitchen')).toBe('/kds/kitchen');
  expect(rotaDoSetor('kitchen', '/kds/grill')).toBe('/kds/grill');
  expect(rotaDoSetor('bar', '/kds/kitchen')).toBe('/kds/bar');
  expect(rotaDoSetor('kitchen', 'https://outro.site')).toBe('/kds/kitchen');
  expect(rotaDoSetor('cashier')).toBe('/login');
  const agora = Date.parse('2026-12-21T12:00:00Z');
  expect(haQuanto(null, agora)).toBe('nunca');
  expect(haQuanto('2026-12-21T11:57:00Z', agora)).toBe('há 3 min');
  expect(haQuanto('2026-12-21T09:00:00Z', agora)).toBe('há 3 h');
  expect(haQuanto('2026-12-20T12:00:00Z', agora)).toBe('há 1 dia');
});

test('ativar: manda o código e abre a tela do setor', async () => {
  mockAtivar.mockResolvedValue({ role: 'bar', is_device: true });
  await act(async () => root.render(<AtivarAparelhoPage />));
  expect(q('ativar-enviar').disabled).toBe(true);
  await act(async () => digitar(q('ativar-codigo'), 'abcd efgh'));
  expect(q('ativar-codigo').value).toBe('ABCD-EFGH');
  await act(async () => q('ativar-enviar').click());
  expect(mockAtivar).toHaveBeenCalledWith('ABCD-EFGH');
  expect(mockNavigate).toHaveBeenCalledWith('/kds/bar', { replace: true });
});

test('ativar: a janela volta para a tela em que estava', async () => {
  mockTela = '?tela=/kds/grill';
  mockAtivar.mockResolvedValue({ role: 'kitchen', is_device: true });
  await act(async () => root.render(<AtivarAparelhoPage />));
  await act(async () => digitar(q('ativar-codigo'), 'ABCDEFGH'));
  await act(async () => q('ativar-enviar').click());
  expect(mockNavigate).toHaveBeenCalledWith('/kds/grill', { replace: true });
});

test('ativar: código recusado mostra o motivo do servidor', async () => {
  mockAtivar.mockRejectedValue({ response: { status: 401, data: { detail: 'Código inválido ou vencido.' } } });
  await act(async () => root.render(<AtivarAparelhoPage />));
  await act(async () => digitar(q('ativar-codigo'), 'AAAAAAAA'));
  await act(async () => q('ativar-enviar').click());
  expect(q('ativar-erro').textContent).toBe('Código inválido ou vencido.');
  expect(mockNavigate).not.toHaveBeenCalled();
});

test('Aparelhos: lista com último uso e separa os desconectados', async () => {
  mockApi.getAll.mockResolvedValue({ data: [
    { id: 'a1', name: 'Tablet cozinha', sector: 'kitchen', sector_label: 'Cozinha', activated_at: '2026-12-20T10:00:00Z',
      last_used_at: null, revoked_at: null, code_pending: false },
    { id: 'a2', name: 'Tablet velho', sector: 'bar', sector_label: 'Bar', revoked_at: '2026-12-01T10:00:00Z' },
  ] });
  await act(async () => root.render(<AparelhosPage />));
  expect(q('aparelho-a1')).not.toBeNull();
  expect(q('aparelho-uso-a1').textContent).toBe('Último uso: nunca');
  expect(q('aparelho-a2')).toBeNull();
  expect(container.textContent).toContain('Desconectados (1)');
});

test('Aparelhos: código novo aparece uma vez para o superadmin', async () => {
  mockApi.getAll.mockResolvedValue({ data: [
    { id: 'a1', name: 'Tablet cozinha', sector: 'kitchen', sector_label: 'Cozinha', activated_at: 'x', revoked_at: null },
  ] });
  mockApi.newCode.mockResolvedValue({ data: { device: { name: 'Tablet cozinha' }, code: 'WXYZ-2345', expires_in: 600 } });
  await act(async () => root.render(<AparelhosPage />));
  await act(async () => q('aparelho-codigo-a1').click());
  expect(mockApi.newCode).toHaveBeenCalledWith('a1');
  expect(q('aparelho-codigo-mostrado').textContent).toBe('WXYZ-2345');
});

test('Aparelhos: Desconectar é visível, confirma com o nome e guarda o histórico', async () => {
  const ativo = { id: 'a1', name: 'PC da cozinha', sector: 'kitchen', sector_label: 'Cozinha', activated_at: '2026-12-26T20:43:00Z',
    activated_by_name: 'Sol', last_used_at: '2026-12-26T20:44:00Z', revoked_at: null };
  mockApi.getAll.mockResolvedValueOnce({ data: [ativo] })
    .mockResolvedValue({ data: [{ ...ativo, revoked_at: '2026-12-26T20:50:00Z', revoked_by_name: 'Ana' }] });
  mockApi.revoke.mockResolvedValue({ data: {} });
  await act(async () => root.render(<AparelhosPage />));
  expect(q('aparelho-desconectar-a1').textContent).toContain('Desconectar');
  await act(async () => q('aparelho-desconectar-a1').click());
  expect(mockApi.revoke).not.toHaveBeenCalled();
  expect(container.textContent).toMatch(/A tela de PC da cozinha sai na hora e vai pedir um código novo/);
  await act(async () => q('aparelho-confirmar-desconectar').click());
  expect(mockApi.revoke).toHaveBeenCalledWith('a1');
  expect(q('aparelho-a1')).toBeNull();
  expect(q('aparelho-desligado-a1').textContent).toMatch(/código de Sol.*Último uso: .*Desconectado em .* por Ana/);
});

test('ativar: avisa quando uma pessoa está usando o navegador', async () => {
  await act(async () => root.render(<AtivarAparelhoPage />));
  expect(q('ativar-aviso-sessao')).toBeNull();
  mockUser = { id: 'sol', name: 'Sol', role: 'superadmin' };
  await act(async () => root.render(<AtivarAparelhoPage key="2" />));
  expect(q('ativar-aviso-sessao').textContent).toContain('Sol');
});

test('sair deste aparelho: só no aparelho fixo, pede o PIN e mostra o erro', async () => {
  const { SairDoAparelho } = require('../components/SairDoAparelho');
  mockUser = { id: 'u', name: 'Cris', role: 'kitchen' };
  await act(async () => root.render(<SairDoAparelho />));
  expect(q('sair-do-aparelho')).toBeNull();
  mockUser = { id: 'device:1', name: 'PC da cozinha', role: 'kitchen', is_device: true };
  await act(async () => root.render(<SairDoAparelho key="2" />));
  await act(async () => q('sair-do-aparelho').click());
  expect(q('sair-confirmar').disabled).toBe(true);
  mockSair.mockRejectedValueOnce({ response: { data: { detail: 'PIN incorreto. Restam 4 tentativa(s).' } } });
  await act(async () => digitar(q('sair-pin'), '1357'));
  await act(async () => q('sair-confirmar').click());
  expect(mockSair).toHaveBeenCalledWith('1357');
  expect(q('sair-erro').textContent).toContain('PIN incorreto');
  expect(q('sair-pin').value).toBe('');
});
