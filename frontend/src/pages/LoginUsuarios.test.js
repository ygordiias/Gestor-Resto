// Login por usuário curto e cadastro com usuário sugerido e e-mail opcional.
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import LoginPage from './LoginPage';
import UsersPage from './UsersPage';

const mockLogin = jest.fn();
const mockCriados = [];
const mockErros = [];
let mockUsuarios = [];
let mockEu = null;
jest.mock('../contexts/AuthContext', () => ({
  useAuth: () => ({ user: mockEu, login: mockLogin, updateUser: () => {} }),
}));
jest.mock('react-router-dom', () => ({ useNavigate: () => () => {} }), { virtual: true });
jest.mock('../lib/api', () => ({
  usersAPI: {
    getAll: () => Promise.resolve({ data: mockUsuarios }),
    create: (d) => { mockCriados.push(d); return Promise.resolve({ data: d }); },
    update: () => Promise.resolve({}),
    catalog: () => Promise.resolve({ data: { areas: [], codigos: [], modelos: [], posso_liberar: [],
      posso_dar_cargo: mockEu?.role !== 'admin' } }), // PR 3: só o superadmin dá cargo
  },
  authorizationAPI: {},
}));
jest.mock('../lib/autorizacao', () => ({ abrirCriarPin: () => {}, ehAdmin: () => false }));
jest.mock('../components/Layout', () => ({ children }) => <div>{children}</div>);
jest.mock('../components/Logo', () => ({ Logo: () => null }));
jest.mock('../components/Assinatura', () => () => null);
jest.mock('sonner', () => ({ toast: { success: () => {}, error: (m) => mockErros.push(m) } }));
jest.mock('../components/ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('../components/ui/input', () => ({ Input: (p) => <input {...p} /> }));
jest.mock('../components/ui/label', () => ({ Label: ({ children, htmlFor }) => <label htmlFor={htmlFor}>{children}</label> }));
jest.mock('../components/ui/badge', () => ({ Badge: ({ children }) => <span>{children}</span> }));
jest.mock('../components/ui/switch', () => ({ Switch: () => null }));
jest.mock('../components/ui/card', () => {
  const Passa = ({ children }) => <div>{children}</div>;
  return { Card: Passa, CardContent: Passa, CardHeader: Passa, CardTitle: Passa, CardDescription: Passa };
});
jest.mock('../components/ui/select', () => {
  const Passa = ({ children }) => <div>{children}</div>;
  return { Select: Passa, SelectContent: () => null, SelectItem: Passa, SelectTrigger: Passa, SelectValue: () => null };
});
jest.mock('../components/ui/dialog', () => {
  const Passa = ({ children }) => <div>{children}</div>;
  return { Dialog: ({ open, children }) => (open ? <div>{children}</div> : null), DialogContent: Passa,
    DialogHeader: Passa, DialogTitle: Passa, DialogFooter: Passa };
});

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let box;
let root;
beforeEach(() => {
  mockCriados.length = 0;
  mockErros.length = 0;
  mockLogin.mockReset();
  box = document.createElement('div');
  document.body.appendChild(box);
  root = createRoot(box);
});
afterEach(() => { act(() => root.unmount()); box.remove(); });

const q = (id) => box.querySelector(`[data-testid="${id}"]`);
const digitar = (id, valor) => {
  const el = q(id);
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
  act(() => { setter.call(el, valor); el.dispatchEvent(new Event('input', { bubbles: true })); });
};
const clicar = async (el) => { await act(async () => { el.click(); }); };

test('login: campo "Usuário" aceita texto e envia o que foi digitado', async () => {
  mockLogin.mockResolvedValue({ name: 'Ana', role: 'waiter' });
  await act(async () => root.render(<LoginPage />));
  expect(box.textContent).toContain('Usuário');
  expect(q('login-email').getAttribute('type')).toBe('text');
  digitar('login-email', 'Ana.Emaus');
  digitar('login-password', 'segredo123');
  await act(async () => { q('login-submit').closest('form').requestSubmit(); });
  expect(mockLogin).toHaveBeenCalledWith('Ana.Emaus', 'segredo123');
});

test('cadastro: sugere o usuário pelo nome, sem repetir, e aceita sem e-mail', async () => {
  mockUsuarios = [{ id: 'u1', name: 'Ana Lima', username: 'ana.emaus', role: 'waiter', is_active: true }];
  await act(async () => root.render(<UsersPage />));
  await clicar(q('add-user-btn'));
  digitar('user-name-input', 'Ana Souza');
  expect(q('user-username-input').value).toBe('ana2.emaus');
  digitar('user-password-input', 'senha-boa-1');
  await clicar(q('save-user-btn'));
  expect(mockErros).toEqual([]);
  expect(mockCriados[0]).toMatchObject({ name: 'Ana Souza', username: 'ana2.emaus', email: '' });
});

test('cadastro: usuário editado à mão não é trocado pela sugestão', async () => {
  mockUsuarios = [];
  await act(async () => root.render(<UsersPage />));
  await clicar(q('add-user-btn'));
  digitar('user-username-input', 'cozinha.emaus');
  digitar('user-name-input', 'Tela da cozinha');
  expect(q('user-username-input').value).toBe('cozinha.emaus');
});

test('cadastro: sem usuário e sem e-mail não salva', async () => {
  mockUsuarios = [];
  await act(async () => root.render(<UsersPage />));
  await clicar(q('add-user-btn'));
  digitar('user-name-input', 'Bia');
  digitar('user-username-input', '');
  digitar('user-password-input', 'senha-boa-1');
  await clicar(q('save-user-btn'));
  expect(mockCriados).toEqual([]);
  expect(mockErros[0]).toContain('usuário');
});

test('"Desconectar telas" aparece para todos os perfis (menos superadmin, para admin)', async () => {
  mockEu = { id: 'adm', role: 'admin' };
  mockUsuarios = [
    { id: 'cx', name: 'Caixa', username: 'caixa.emaus', role: 'cashier', is_active: true },
    { id: 'gc', name: 'Garçom', username: 'garcom.emaus', role: 'waiter', is_active: true },
    { id: 'sa', name: 'Dono', username: 'dono.emaus', role: 'superadmin', is_active: true },
  ];
  await act(async () => root.render(<UsersPage />));
  expect(q('revoke-sessions-cx')).not.toBeNull();
  expect(q('revoke-sessions-gc')).not.toBeNull();
  expect(q('revoke-sessions-sa')).toBeNull();
  mockEu = null;
});
