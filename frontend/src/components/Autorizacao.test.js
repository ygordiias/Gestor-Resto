// PIN de autorização: o que o diálogo pede, o que envia e a criação do PIN do administrador.
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { AutorizacaoDialog } from './Autorizacao';
import PinAvisos, { CriarPinDialog } from './PinAdmin';
import { abrirCriarPin, codigoDoAparelho, marcarPinObrigatorio, semPin, soNumeros } from '../lib/autorizacao';

let mockUser;
let mockModo;
let mockRota = '/cashier';
const mockErros = [];
const mockSalvos = [];
const mockSair = jest.fn();
const mockAtualizar = jest.fn();
const mockEventos = {};
let mockAlertas = [];
jest.mock('../lib/api', () => ({
  authorizationAPI: {
    mode: () => mockModo(),
    savePin: (pin, senha) => { mockSalvos.push([pin, senha]); return Promise.resolve({}); },
    alerts: () => Promise.resolve({ data: mockAlertas }),
    alertsSeen: () => { mockAlertas = []; return Promise.resolve({}); },
  },
}));
jest.mock('../lib/socket', () => ({
  __esModule: true, default: { on: (e, fn) => { mockEventos[e] = fn; }, off: (e) => { delete mockEventos[e]; } },
}));
jest.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({ user: mockUser, logout: mockSair, updateUser: mockAtualizar }),
}));
jest.mock('react-router-dom', () => ({ useLocation: () => ({ pathname: mockRota }) }), { virtual: true });
jest.mock('sonner', () => ({ toast: { success: () => {}, warning: () => {}, error: (m) => mockErros.push(m) } }));
jest.mock('./ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('./ui/input', () => ({ Input: (p) => <input {...p} /> }));
jest.mock('./ui/label', () => ({ Label: ({ children }) => <span>{children}</span> }));
jest.mock('./ui/dialog', () => {
  const Passa = ({ children }) => <div>{children}</div>;
  return { Dialog: ({ open, children }) => (open ? <div>{children}</div> : null), DialogContent: Passa,
    DialogHeader: Passa, DialogTitle: Passa, DialogDescription: Passa, DialogFooter: Passa };
});

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
const abrir = async (elemento) => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(elemento); });
};
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const digitar = (id, valor) => act(() => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(q(id), valor);
  q(id).dispatchEvent(new Event('input', { bubbles: true }));
});
const enviar = (id) => act(async () => { q(id).dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })); });

const caixa = { id: 'c', role: 'cashier' };
const admin = { id: 'a', role: 'admin', has_pin: true };
let acao;
let fechou;

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  mockErros.length = 0;
  mockSalvos.length = 0;
  mockAlertas = [];
  mockSair.mockClear();
  mockAtualizar.mockClear();
  mockRota = '/cashier';
  mockUser = caixa;
  mockModo = jest.fn(() => Promise.resolve({ data: { mode: 'pin' } }));
  fechou = jest.fn();
  acao = { titulo: 'Sangria', descricao: '', botao: 'Registrar', confirmar: jest.fn(() => Promise.resolve()) };
});
afterEach(() => { act(() => root.unmount()); container.remove(); });

test('caixa: pede só PIN e motivo, nunca e-mail e senha', async () => {
  await abrir(<AutorizacaoDialog acao={acao} onClose={fechou} />);
  expect(q('autorizacao-email')).toBeNull();
  await enviar('autorizacao-dialog');
  digitar('autorizacao-motivo', ' troco ');
  digitar('autorizacao-pin', '12');
  await enviar('autorizacao-dialog');
  expect(mockErros).toEqual(['Informe o motivo', 'Peça o PIN do administrador (4 a 6 números)']);
  expect(acao.confirmar).not.toHaveBeenCalled();
  digitar('autorizacao-pin', '48a29-17999');
  expect(q('autorizacao-pin').value).toBe('482917');
  await enviar('autorizacao-dialog');
  expect(acao.confirmar).toHaveBeenCalledWith('troco', { pin: '482917', device_id: codigoDoAparelho() });
  expect(fechou).toHaveBeenCalled();
});

test('o navegador não guarda o PIN: o campo não é do tipo senha', async () => {
  await abrir(<AutorizacaoDialog acao={acao} onClose={fechou} />);
  expect(q('autorizacao-pin').type).toBe('text');
  expect(q('autorizacao-pin').getAttribute('autocomplete')).toBe('off');
});

test('PIN errado: mostra a mensagem do servidor, limpa o PIN e continua aberto', async () => {
  acao.confirmar = jest.fn(() => Promise.reject({ response: { data: { detail: 'PIN incorreto. Restam 4 tentativa(s).' } } }));
  await abrir(<AutorizacaoDialog acao={acao} onClose={fechou} />);
  digitar('autorizacao-motivo', 'troco');
  digitar('autorizacao-pin', '9999');
  await enviar('autorizacao-dialog');
  expect(mockErros).toEqual(['PIN incorreto. Restam 4 tentativa(s).']);
  expect(q('autorizacao-pin').value).toBe('');
  expect(q('autorizacao-motivo').value).toBe('troco');
  expect(fechou).not.toHaveBeenCalled();
});

test('admin logado: só motivo, e nem consulta o modo', async () => {
  mockUser = admin;
  await abrir(<AutorizacaoDialog acao={acao} onClose={fechou} />);
  expect(q('autorizacao')).toBeNull();
  digitar('autorizacao-motivo', 'troco');
  await enviar('autorizacao-dialog');
  expect(acao.confirmar).toHaveBeenCalledWith('troco', {});
  expect(mockModo).not.toHaveBeenCalled();
});

test.each([
  ['nenhum PIN criado', () => Promise.resolve({ data: { mode: 'password' } })],
  ['servidor ainda antigo', () => Promise.reject({ response: { status: 404 } })],
])('transição (%s): vale e-mail e senha', async (_, modo) => {
  mockModo = modo;
  await abrir(<AutorizacaoDialog acao={acao} onClose={fechou} />);
  expect(q('autorizacao-pin')).toBeNull();
  digitar('autorizacao-motivo', 'troco');
  digitar('autorizacao-email', 'ana@x');
  digitar('autorizacao-senha', 's3nha');
  await enviar('autorizacao-dialog');
  expect(acao.confirmar).toHaveBeenCalledWith('troco',
    { admin_email: 'ana@x', admin_password: 's3nha', device_id: codigoDoAparelho() });
});

test('criar PIN: obrigatório depois do login, com os dois iguais e a senha da conta', async () => {
  mockUser = { ...admin, has_pin: false };
  marcarPinObrigatorio(true);
  await abrir(<CriarPinDialog />);
  expect(q('criar-pin-sair')).toBeTruthy();
  digitar('criar-pin-pin', '482917');
  digitar('criar-pin-repete', '482918');
  digitar('criar-pin-senha', 'minha');
  await enviar('criar-pin');
  expect(mockErros).toEqual(['Os dois PINs estão diferentes']);
  digitar('criar-pin-repete', '482917');
  await enviar('criar-pin');
  expect(mockSalvos).toEqual([['482917', 'minha']]);
  expect(mockAtualizar).toHaveBeenCalledWith({ has_pin: true });
});

test('criar PIN: quem já estava logado abre pelo aviso; caixa e páginas públicas nunca veem', async () => {
  mockUser = { ...admin, has_pin: false };
  await abrir(<><PinAvisos /><CriarPinDialog /></>);
  expect(q('criar-pin')).toBeNull();
  expect(q('aviso-criar-pin').textContent).toContain('Crie seu PIN de autorização');
  await act(async () => { q('aviso-criar-pin-btn').click(); });
  expect(q('criar-pin')).toBeTruthy();
  mockRota = '/pedir/emaus';
  await act(async () => { root.render(<><PinAvisos /><CriarPinDialog /></>); });
  expect(q('criar-pin')).toBeNull();
  mockRota = '/cashier';
  mockUser = caixa;
  await act(async () => { root.render(<><PinAvisos /><CriarPinDialog /></>); abrirCriarPin(); });
  expect(q('criar-pin')).toBeNull();
  expect(q('aviso-criar-pin')).toBeNull();
});

test('superadmin vê o bloqueio na hora e dá ciente', async () => {
  mockUser = { id: 's', role: 'superadmin', has_pin: true };
  await abrir(<PinAvisos />);
  expect(q('aviso-bloqueio')).toBeNull();
  mockAlertas = [{ id: '1', user_name: 'Carla', action: 'Sangria', created_at: '2026-12-20T23:00:00+00:00' }];
  await act(async () => { mockEventos.pin_blocked({ user_name: 'Carla' }); });
  expect(q('aviso-bloqueio').textContent).toContain('conta Carla · Sangria');
  await act(async () => { q('aviso-bloqueio-ciente').click(); });
  expect(q('aviso-bloqueio')).toBeNull();
});

test('admin comum não assina o aviso de bloqueio', async () => {
  mockUser = admin;
  await abrir(<PinAvisos />);
  expect(mockEventos.pin_blocked).toBeUndefined();
});

test('ajudas', async () => {
  await abrir(<div />);
  expect(soNumeros('12 3a4567890')).toBe('123456');
  expect(semPin({ role: 'admin' })).toBe(false); // servidor antigo não manda has_pin
  expect(semPin({ role: 'admin', has_pin: false })).toBe(true);
  expect(semPin({ role: 'cashier', has_pin: false })).toBe(false);
  expect(codigoDoAparelho()).toBe(codigoDoAparelho());
});
