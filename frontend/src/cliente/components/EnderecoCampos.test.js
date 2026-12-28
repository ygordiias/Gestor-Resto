import React, { act, useState } from 'react';
import { createRoot } from 'react-dom/client';
import EnderecoCampos from './EnderecoCampos';
import { limparCache } from '../viaCep';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const ZONAS = [{ id: 'z1', name: 'Centro', fee: 8.5 }, { id: 'z2', name: 'Vila Nery', fee: 9 }, { id: 'z3', name: 'Vila Monteiro (Gleba I)', fee: 9 }, { id: 'z4', name: 'Vila Monteiro (Gleba II)', fee: 9 }];
const cep = (n, bairro, extra = {}) => ({ cep: n, logradouro: 'Rua Episcopal', complemento: '', unidade: '', bairro, localidade: 'São Carlos', uf: 'SP', ...extra });

let container; let root; let form; let responder;
function Tela() {
  const [f, setF] = useState({ address: '', number: '', cep: '', complement: '', delivery_zone_id: '' });
  form = f;
  return <EnderecoCampos form={f} zones={ZONAS} onMudar={(c) => setF((p) => ({ ...p, ...c }))} retiradaDisponivel onRetirar={() => {}} />;
}
const q = (id) => container.querySelector(`[data-testid="${id}"]`);
const type = (el, v) => {
  const P = el.tagName === 'SELECT' ? window.HTMLSelectElement : window.HTMLInputElement;
  Object.getOwnPropertyDescriptor(P.prototype, 'value').set.call(el, v);
  el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
};
const digitar = (id, v) => act(async () => { type(q(id), v); });
const passar = (ms) => act(async () => { jest.advanceTimersByTime(ms); for (let i = 0; i < 10; i += 1) await Promise.resolve(); });

beforeEach(async () => {
  jest.useFakeTimers();
  limparCache();
  responder = () => [cep('13560-049', 'Centro'), cep('13560-570', 'Vl. Nery'), cep('13560-111', 'Parque Itaipu'), cep('13560-222', 'Vila Monteiro')];
  global.fetch = jest.fn(async (url) => ({ ok: true, json: async () => responder(url) }));
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container);
  await act(async () => { root.render(<Tela />); });
});
afterEach(() => { act(() => root.unmount()); container.remove(); delete global.fetch; jest.useRealTimers(); });

test('espera 400 ms sem digitar e faz uma busca só; o toque preenche rua, CEP, bairro e taxa', async () => {
  await digitar('input-address', 'Ep');
  await passar(1000);
  expect(global.fetch).not.toHaveBeenCalled();
  await digitar('input-address', 'Epi');
  await passar(300);
  await digitar('input-address', 'Episcopal, 1800');
  await passar(399);
  expect(global.fetch).not.toHaveBeenCalled();
  await passar(1);
  expect(global.fetch).toHaveBeenCalledTimes(1);
  expect(q('sugestao-13560-570').textContent).toBe('Rua EpiscopalVl. Nery — 13560-570');
  await act(async () => { q('sugestao-13560-570').click(); });
  expect(form).toMatchObject({ address: 'Rua Episcopal', number: '1800', cep: '13560-570', delivery_zone_id: 'z2' });
  expect(q('input-zone').selectedOptions[0].textContent).toMatch(/Vila Nery · entrega R\$\s9,00/);
  expect(q('sugestoes')).toBeNull();
  expect(document.activeElement).toBe(q('input-number'));
  await passar(1000);
  expect(global.fetch).toHaveBeenCalledTimes(1); // preencher não busca de novo
  await digitar('input-address', 'Rua Ou');
  expect(form).toMatchObject({ number: '', cep: '', delivery_zone_id: '' }); // outra rua: número, bairro e taxa antigos não ficam
});

test('bairro sem entrega avisa pelo nome e deixa escolher na lista; na dúvida, o cliente escolhe', async () => {
  await digitar('input-address', 'Episcopal'); await passar(400);
  await act(async () => { q('sugestao-13560-111').click(); });
  expect(form.delivery_zone_id).toBe('fora');
  expect(q('bairro-fora').textContent).toMatch(/Não entregamos em Parque Itaipu ainda\./);
  await digitar('input-zone', 'z1');
  expect(form.delivery_zone_id).toBe('z1');
  expect(q('bairro-fora')).toBeNull();
  await digitar('input-address', 'Episcopal '); await passar(400);
  await act(async () => { q('sugestao-13560-222').click(); });
  expect(form.delivery_zone_id).toBe('');
  expect(q('bairro-duvida').textContent).toMatch(/Vila Monteiro/);
});

test('CEP preenche tudo, no campo próprio ou no da rua; de outra cidade, avisa', async () => {
  responder = () => cep('13560-049', 'Centro');
  await digitar('input-cep', '13560049'); await passar(400);
  expect(form).toMatchObject({ address: 'Rua Episcopal', number: '', cep: '13560-049', delivery_zone_id: 'z1' });
  await digitar('input-address', '13560-049'); await passar(400);
  expect(form).toMatchObject({ address: 'Rua Episcopal', number: '', cep: '13560-049', delivery_zone_id: 'z1' });
  responder = () => cep('01001-000', 'Sé', { localidade: 'São Paulo' });
  await digitar('input-cep', '01001000'); await passar(400);
  expect(q('endereco-aviso').textContent).toMatch(/é de São Paulo\/SP/);
  expect(form.delivery_zone_id).toBe('');
});

test('ViaCEP fora do ar: avisa e tudo segue à mão', async () => {
  global.fetch = jest.fn(() => Promise.reject(new Error('rede')));
  await digitar('input-address', 'Rua Episcopal'); await passar(400);
  expect(q('endereco-aviso').textContent).toMatch(/Preencha à mão/);
  await digitar('input-number', '10'); await digitar('input-zone', 'z1');
  expect(form).toMatchObject({ address: 'Rua Episcopal', number: '10', delivery_zone_id: 'z1' });
});

test('resposta atrasada de uma busca antiga não troca as sugestões da nova', async () => {
  const soltar = {};
  global.fetch = jest.fn((url) => new Promise((r) => { soltar[url.includes('episcopal') ? 'velha' : 'nova'] = (d) => r({ ok: true, json: async () => d }); }));
  await digitar('input-address', 'episcopal'); await passar(400);
  await digitar('input-address', 'aquidaban'); await passar(400);
  await act(async () => { soltar.nova([cep('13560-120', 'Centro', { logradouro: 'Rua Aquidaban' })]); });
  await act(async () => { soltar.velha([cep('13560-049', 'Centro')]); });
  expect(q('sugestoes').textContent).toMatch(/Aquidaban/);
  expect(q('sugestoes').textContent).not.toMatch(/Episcopal/);
});
