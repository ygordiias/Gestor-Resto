// PR 3: tela de usuário com as telas em caixas de marcar.
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import UsersPage from './UsersPage';

const mockSalvos = [];
let mockEu = null;
let mockCatalogo = null;
let mockUsuarios = [];
jest.mock('../contexts/AuthContext', () => ({ useAuth: () => ({ user: mockEu, updateUser: () => {} }) }));
jest.mock('../lib/api', () => ({
  usersAPI: {
    getAll: () => Promise.resolve({ data: mockUsuarios }),
    create: (d) => { mockSalvos.push(['novo', d]); return Promise.resolve({ data: d }); },
    update: (id, d) => { mockSalvos.push([id, d]); return Promise.resolve({ data: d }); },
    catalog: () => Promise.resolve({ data: mockCatalogo }),
    history: () => Promise.resolve({ data: [{ id: 'h1', em: '2026-12-22T15:00:00Z', por_name: 'Carla',
      antes: { role: 'waiter', codigos: ['mesas'] }, depois: { role: 'waiter', codigos: ['mesas', 'caixa'] } }] }),
  },
  authorizationAPI: {},
}));
jest.mock('../lib/autorizacao', () => ({ abrirCriarPin: () => {}, ehAdmin: () => false }));
jest.mock('../components/Layout', () => ({ children }) => <div>{children}</div>);
jest.mock('sonner', () => ({ toast: { success: () => {}, error: () => {} } }));
jest.mock('../components/ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('../components/ui/input', () => ({ Input: (p) => <input {...p} /> }));
jest.mock('../components/ui/label', () => ({ Label: ({ children }) => <label>{children}</label> }));
jest.mock('../components/ui/badge', () => ({ Badge: ({ children }) => <span>{children}</span> }));
jest.mock('../components/ui/switch', () => ({ Switch: () => null }));
jest.mock('../components/ui/card', () => {
  const Passa = ({ children, ...p }) => <div data-testid={p['data-testid']}>{children}</div>;
  return { Card: Passa, CardContent: Passa, CardHeader: Passa, CardTitle: Passa };
});
jest.mock('../components/ui/select', () => {
  const Passa = ({ children }) => <div>{children}</div>;
  return { Select: Passa, SelectContent: Passa, SelectItem: ({ value, children }) => <span data-modelo={value}>{children}</span>,
    SelectTrigger: Passa, SelectValue: () => null };
});
jest.mock('../components/ui/dialog', () => {
  const Passa = ({ children }) => <div>{children}</div>;
  return { Dialog: ({ open, children }) => (open ? <div>{children}</div> : null), DialogContent: Passa,
    DialogHeader: Passa, DialogTitle: Passa, DialogFooter: Passa };
});
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const CATALOGO = (superadmin) => ({
  areas: [{ id: 'salao', nome: 'Salão' }, { id: 'caixa', nome: 'Caixa' }, { id: 'gestao', nome: 'Gestão' }],
  codigos: [
    { codigo: 'mesas', area: 'salao', nome: 'Mesas e comandas', tipo: 'aba' },
    { codigo: 'fichas', area: 'salao', nome: 'Fichas técnicas', tipo: 'aba' },
    { codigo: 'caixa', area: 'caixa', nome: 'Caixa', tipo: 'aba' },
    { codigo: 'financeiro', area: 'gestao', nome: 'Financeiro', tipo: 'aba' },
  ],
  modelos: [{ modelo: 'waiter', nome: 'Garçom', codigos: ['fichas', 'mesas'] }],
  posso_liberar: superadmin ? ['caixa', 'fichas', 'financeiro', 'mesas'] : ['caixa', 'fichas', 'mesas'],
  posso_dar_cargo: superadmin,
});
const JOAO = { id: 'u-joao', name: 'João', username: 'joao', role: 'waiter', is_active: true, liberados: [], retirados: [] };
const SOL = { id: 'u-sol', name: 'Sol', username: 'sol', role: 'superadmin', is_active: true, liberados: [], retirados: [] };

let box; let root;
const q = (id) => box.querySelector(`[data-testid="${id}"]`);
const clicar = async (el) => { await act(async () => { el.click(); }); };
const abrir = async (eu, superadmin) => {
  mockEu = eu; mockCatalogo = CATALOGO(superadmin); mockUsuarios = [JOAO, SOL];
  await act(async () => root.render(<UsersPage />));
};
beforeEach(() => { mockSalvos.length = 0; box = document.createElement('div'); document.body.appendChild(box); root = createRoot(box); });
afterEach(() => { act(() => root.unmount()); box.remove(); });

test('gerente libera Caixa para o João, só esse ajuste vai ao servidor; Gestão fica travada', async () => {
  await abrir({ id: 'u-ana', role: 'admin', codigos: ['usuarios'] }, false);
  expect(q('edit-user-u-sol')).toBeNull(); // conta do superadmin: o gerente não mexe
  expect(box.querySelector('[data-modelo="admin"]')).toBeNull(); // nem dá cargo
  await clicar(q('edit-user-u-joao'));
  expect(q('codigo-mesas').checked).toBe(true);
  expect(q('origem-mesas').textContent).toBe('do modelo');
  expect(q('codigo-caixa').checked).toBe(false);
  expect(q('codigo-financeiro').disabled).toBe(true);
  expect(q('area-so-superadmin-gestao')).not.toBeNull(); // no celular não há "passar o mouse": o aviso fica escrito
  expect(q('area-so-superadmin-salao')).toBeNull();
  await clicar(q('codigo-caixa'));
  expect(q('origem-caixa').textContent).toBe('liberado');
  await clicar(q('codigo-fichas'));
  expect(q('origem-fichas').textContent).toBe('retirado');
  await clicar(q('save-user-btn'));
  const [id, dados] = mockSalvos[0];
  expect(id).toBe('u-joao');
  expect([dados.role, dados.liberados, dados.retirados]).toEqual(['waiter', ['caixa'], ['fichas']]);
});

test('voltar ao modelo limpa os ajustes; histórico em palavras', async () => {
  mockUsuarios = [];
  await abrir({ id: 'u-sol', role: 'superadmin' }, true);
  await clicar(q('edit-user-u-joao'));
  await clicar(q('codigo-financeiro')); // superadmin pode liberar Gestão
  expect(q('origem-financeiro').textContent).toBe('liberado');
  await clicar(q('voltar-ao-modelo'));
  expect(q('codigo-financeiro').checked).toBe(false);
  await clicar(q('abrir-historico'));
  expect(q('user-historico').textContent).toContain('Ganhou: Caixa');
  expect(q('user-historico').textContent).toContain('Carla');
});

test('cartão mostra o modelo e os ajustes; ninguém muda as próprias telas', async () => {
  mockEu = { id: 'u-joao', role: 'waiter', codigos: ['usuarios'] };
  mockCatalogo = CATALOGO(false);
  mockUsuarios = [{ ...JOAO, liberados: ['caixa'], retirados: ['fichas'] }];
  await act(async () => root.render(<UsersPage />));
  expect(q('user-resumo-u-joao').textContent).toBe('Garçom + Caixa − Fichas técnicas');
  await clicar(q('edit-user-u-joao'));
  expect(q('permissoes-travadas')).not.toBeNull();
  expect(q('codigo-mesas').disabled).toBe(true);
});

test('gerente edita os próprios dados, mas não se desativa', async () => {
  mockEu = { id: 'u-ana', role: 'admin', codigos: ['usuarios'] };
  mockCatalogo = CATALOGO(false);
  mockUsuarios = [{ id: 'u-ana', name: 'Ana', username: 'ana', role: 'admin', is_active: true }, { ...JOAO, id: 'u-beto', role: 'admin' }];
  await act(async () => root.render(<UsersPage />));
  expect(q('edit-user-u-ana')).not.toBeNull();
  expect(q('delete-user-u-ana')).toBeNull();
  expect(q('edit-user-u-beto')).toBeNull(); // outro gerente: só o superadmin
});
