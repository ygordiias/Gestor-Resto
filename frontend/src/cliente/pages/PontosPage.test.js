import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import PontosPage from './PontosPage';
import AtalhoPontos from '../components/AtalhoPontos';

const mockNavigate = jest.fn();
jest.mock('react-router-dom', () => ({ useNavigate: () => mockNavigate }), { virtual: true });
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
beforeEach(() => { mockNavigate.mockClear(); container = document.createElement('div'); root = createRoot(container); });
afterEach(() => act(() => root.unmount()));
const q = (id) => container.querySelector(`[data-testid="${id}"]`);

test('Seus pontos mostra "Em breve" e nenhum saldo, regra ou resgate', async () => {
  await act(async () => { root.render(<PontosPage />); });
  const texto = q('pontos').textContent;
  expect(q('pontos-em-breve').textContent).toBe('Em breve');
  expect(texto).not.toMatch(/\d+\s*(pontos|pts)/i); // nenhum número de pontos
  expect(texto).not.toMatch(/R\$/); // nenhuma regra de valor
  expect(texto).not.toMatch(/Resgatar|saldo/i);
  expect(container.querySelector('a[href], button:not([data-testid="loja-voltar"])')).toBeNull();
  await act(async () => { q('loja-voltar').click(); });
  expect(mockNavigate).toHaveBeenCalledWith('/pedir');
});

test('atalhos do topo e da sacola levam a Seus pontos e dizem "em breve"', async () => {
  await act(async () => { root.render(<><AtalhoPontos /><AtalhoPontos variante="sacola" /></>); });
  expect(q('pontos-topo').textContent).toMatch(/Pontos\s*Em breve/);
  expect(q('pontos-sacola').textContent).toMatch(/em breve/);
  await act(async () => { q('pontos-topo').click(); });
  await act(async () => { q('pontos-sacola').click(); });
  expect(mockNavigate.mock.calls).toEqual([['/pedir/pontos'], ['/pedir/pontos']]);
});
