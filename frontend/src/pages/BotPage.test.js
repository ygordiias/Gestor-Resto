import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import BotPage from './BotPage';
import api from '../lib/api';

jest.mock('../lib/api', () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn() } }));
// Os componentes de ui usam o alias "@/", que o Jest do projeto não resolve.
jest.mock('../components/Layout', () => ({ children }) => <div>{children}</div>);
jest.mock('../components/ui/card', () => ({ Card: ({ children }) => <div>{children}</div>, CardContent: ({ children }) => <div>{children}</div> }));
jest.mock('../components/ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('../components/ui/input', () => ({ Input: p => <input {...p} /> }));
jest.mock('../components/ui/badge', () => ({ Badge: ({ children }) => <span>{children}</span> }));
jest.mock('sonner', () => ({ toast: { success: jest.fn(), error: jest.fn() } }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const CONFIG = {
  link_loja: null, categorias_lanche: ['c-hamb'], ia_ativa: false, padrao: true,
  categorias: [{ id: 'c-hamb', name: 'Hambúrgueres' }, { id: 'c-beb', name: 'Bebidas' }],
  ia: { chave_configurada: false, modelo: 'claude-opus-5-5' },
};
const STATUS = { lanches_sem_referencia: ['Zaqueu'], referencias_nao_revisadas: ['Jonas', 'Keto'], referencias_fora_do_cardapio: [] };

let container;
let root;
beforeEach(() => {
  api.get.mockImplementation(url => Promise.resolve({ data: url === '/bot/config' ? CONFIG : STATUS }));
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

test('mostra lanches sem referência, referências a revisar e a IA desligada sem chave', async () => {
  await act(async () => root.render(<BotPage />));
  expect(q('bot-sem-referencia').textContent).toContain('Zaqueu');
  expect(q('bot-nao-revisadas').textContent).toContain('(2)');
  expect(q('bot-fora-cardapio').textContent).toContain('Todas as referências têm lanche no cardápio.');
  expect(q('bot-ia').disabled).toBe(true);
  expect(q('bot-ia-info').textContent).toContain('sem ANTHROPIC_API_KEY');
  expect(q('bot-cat-c-hamb').checked).toBe(true);
  expect(q('bot-cat-c-beb').checked).toBe(false);
});

test('conversa: envia a mensagem e mostra a resposta com a intenção', async () => {
  api.post.mockResolvedValue({ data: {
    texto: 'O lanche Jonas leva o nome do profeta Jonas (Jonas 1–3): ...', intencao: 'origem_nome',
    lanche: 'Jonas', encaminhar_humano: false, ia: false } });
  await act(async () => root.render(<BotPage />));
  act(() => typeInto(q('bot-nome'), 'Ana'));
  act(() => typeInto(q('bot-mensagem'), 'pq chama jonas'));
  await act(async () => q('bot-enviar').click());
  expect(api.post).toHaveBeenCalledWith('/bot/conversar',
    { mensagem: 'pq chama jonas', nome: 'Ana', telefone: null, tratamento: null });
  expect(q('bot-conversa').textContent).toContain('Jonas 1–3');
  expect(q('bot-conversa').textContent).toContain('origem do nome');
});

test('salvar envia link e categorias marcadas', async () => {
  api.put.mockResolvedValue({ data: {} });
  await act(async () => root.render(<BotPage />));
  act(() => typeInto(q('bot-link'), 'https://emaus.exemplo'));
  act(() => q('bot-cat-c-beb').click());
  await act(async () => q('bot-salvar').click());
  expect(api.put).toHaveBeenCalledWith('/bot/config',
    { link_loja: 'https://emaus.exemplo', categorias_lanche: ['c-hamb', 'c-beb'], ia_ativa: false, alta_demanda: false });
});
