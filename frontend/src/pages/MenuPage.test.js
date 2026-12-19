import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import MenuPage from './MenuPage';
import { productsAPI, categoriesAPI, cmvAPI } from '../lib/api';

const mockPassa = ({ children }) => <div>{children}</div>;
const mockNada = () => null;
jest.mock('react-router-dom', () => ({ useNavigate: () => jest.fn() }), { virtual: true });
jest.mock('../lib/api', () => ({
  productsAPI: { getAll: jest.fn(), getDeleted: jest.fn(), getSiteVisibility: jest.fn(), update: jest.fn() },
  categoriesAPI: { getAll: jest.fn() }, cmvAPI: { getReport: jest.fn() },
}));
jest.mock('../lib/utils', () => ({ cn: (...a) => a.join(' '), formatCurrency: v => `R$ ${v}` }));
// Os componentes de ui usam o alias "@/", que o Jest do projeto não resolve.
jest.mock('../components/Layout', () => p => mockPassa(p));
jest.mock('../components/ui/card', () => ({ Card: ({ children, className, ...p }) => <div {...p}>{children}</div>, CardContent: p => mockPassa(p) }));
jest.mock('../components/ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('../components/ui/input', () => ({ Input: p => <input {...p} /> }));
jest.mock('../components/ui/textarea', () => ({ Textarea: p => <textarea {...p} /> }));
jest.mock('../components/ui/label', () => ({ Label: p => <label {...p} /> }));
jest.mock('../components/ui/badge', () => ({ Badge: p => mockPassa(p) }));
jest.mock('../components/ui/switch', () => ({ Switch: ({ checked, onCheckedChange, ...p }) => (
  <button role="switch" aria-checked={!!checked} onClick={() => onCheckedChange(!checked)} {...p} />) }));
jest.mock('../components/ui/select', () => ({ Select: () => mockNada(), SelectContent: () => null, SelectItem: () => null, SelectTrigger: () => null, SelectValue: () => null }));
jest.mock('../components/ui/dialog', () => ({ Dialog: ({ open, children }) => (open ? <div>{children}</div> : null),
  DialogContent: p => mockPassa(p), DialogHeader: p => mockPassa(p), DialogTitle: p => mockPassa(p), DialogFooter: p => mockPassa(p) }));
jest.mock('../components/ui/tabs', () => ({ Tabs: p => mockPassa(p), TabsList: p => mockPassa(p), TabsTrigger: p => mockPassa(p), TabsContent: p => mockPassa(p) }));
jest.mock('../components/RecipeDialog', () => () => null);
jest.mock('../components/ProductOptionsDialog', () => () => null);
jest.mock('../components/SoftDelete', () => ({ DeleteReasonDialog: () => null, DeletedItemsList: () => null }));
jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const prod = (id, name) => ({ id, name, price: 10, category_id: 'c', type: 'food', is_available: true });
let visivel;
let container;
let root;
beforeEach(async () => {
  visivel = { davi: { visible: true, reason: null, used_in: [] }, arroz: { visible: true, reason: null, used_in: [] },
    bacon: { visible: false, reason: 'adicional', used_in: ['Davi'] } };
  productsAPI.getAll.mockResolvedValue({ data: [prod('davi', 'Davi'), prod('arroz', 'arroz'), prod('bacon', 'Bacon')] });
  productsAPI.getDeleted.mockResolvedValue({ data: [] });
  productsAPI.getSiteVisibility.mockImplementation(() => Promise.resolve({ data: visivel }));
  productsAPI.update.mockResolvedValue({ data: {} });
  cmvAPI.getReport.mockResolvedValue({ data: [] });
  categoriesAPI.getAll.mockResolvedValue({ data: [{ id: 'c', name: 'Lanches', type: 'food' }] });
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => { root.render(<MenuPage />); });
});
afterEach(() => { act(() => root.unmount()); container.remove(); });

const q = id => container.querySelector(`[data-testid="${id}"]`);
const clicar = id => act(async () => { q(id).click(); });

test('desligar a chave no cartão manda só esse campo', async () => {
  visivel = { ...visivel, arroz: { visible: false, reason: 'desligado', used_in: [] } };
  await clicar('site-visible-arroz');
  expect(productsAPI.update).toHaveBeenCalledWith('arroz', { site_visible: false });
  expect(q('site-visible-arroz').getAttribute('aria-checked')).toBe('false');
  expect(q('site-status-arroz').textContent).toBe('Fora da loja online');
});

test('adicional tem a chave travada e diz onde é usado', () => {
  expect(q('site-visible-bacon').disabled).toBe(true);
  expect(q('site-status-bacon').textContent).toBe('Só dentro do lanche (escolha de Davi)');
});

test('formulário de produto novo já vem com a loja ligada', async () => {
  await clicar('add-product-btn');
  expect(q('product-site-visible').getAttribute('aria-checked')).toBe('true');
});
