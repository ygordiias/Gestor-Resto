import { buscarCep, buscarRua, limparCache, separarNumero, soCep, termoDaRua } from './viaCep';

const RUA = { cep: '13560-049', logradouro: 'Rua Episcopal', complemento: 'de 1732/1733 ao fim', unidade: '', bairro: 'Centro', localidade: 'São Carlos', uf: 'SP' };
let respostas;
beforeEach(() => {
  limparCache();
  respostas = [];
  global.fetch = jest.fn(() => { const r = respostas.shift(); return r instanceof Error ? Promise.reject(r) : Promise.resolve({ ok: true, json: () => Promise.resolve(r) }); });
});
afterEach(() => { delete global.fetch; });
const caminhos = () => global.fetch.mock.calls.map(([u]) => decodeURIComponent(u.replace('https://viacep.com.br/ws/', '')));

test('número separado da rua sem estragar nome com número', () => {
  expect(separarNumero('Rua Episcopal, 1200')).toEqual({ rua: 'Rua Episcopal', numero: '1200' });
  expect(separarNumero('Rua Episcopal 1200')).toEqual({ rua: 'Rua Episcopal', numero: '1200' });
  expect(separarNumero('Rua A, s/n')).toEqual({ rua: 'Rua A', numero: 's/n' });
  expect(separarNumero('Rua 7')).toEqual({ rua: 'Rua 7', numero: '' });
  expect(separarNumero('Rua 7 de Setembro, 10')).toEqual({ rua: 'Rua 7 de Setembro', numero: '10' });
});

test('termo: só com 3 letras do nome, abreviação aberta e data por extenso', () => {
  expect(termoDaRua('Rua Ep')).toBeNull();
  expect(termoDaRua('R. Epi')).toEqual({ tipo: 'rua ', nome: 'epi' });
  expect(termoDaRua('Av. São Carlos, 2948')).toEqual({ tipo: 'avenida ', nome: 'sao carlos' });
  expect(termoDaRua('rua 15 de novembro').nome).toBe('quinze de novembro');
  expect(termoDaRua('XV de Novembro').nome).toBe('quinze de novembro');
  expect([soCep('13560-049'), soCep('13560049'), soCep('Rua 13560')]).toEqual(['13560049', '13560049', '']);
});

test('busca em São Carlos/SP, tira agência e repetido, e guarda no cache', async () => {
  respostas = [[RUA, RUA, { ...RUA, cep: '13560-959', unidade: 'AC São Carlos' }]];
  const lista = await buscarRua('episcopal');
  expect(lista).toEqual([{ cep: '13560-049', rua: 'Rua Episcopal', bairro: 'Centro', trecho: 'de 1732/1733 ao fim', cidade: 'São Carlos', uf: 'SP' }]);
  await buscarRua('Episcopal, 1800');
  expect(caminhos()).toEqual(['SP/São Carlos/episcopal/json/']);
});

test('tipo errado: tenta só pelo nome; falha não fica no cache', async () => {
  respostas = [[], [{ ...RUA, logradouro: 'Avenida São Carlos' }], new Error('rede'), [RUA]];
  expect((await buscarRua('Rua São Carlos'))[0].rua).toBe('Avenida São Carlos');
  await expect(buscarRua('Episcopal')).rejects.toThrow('rede');
  expect(await buscarRua('Episcopal')).toHaveLength(1);
});

test('CEP que não existe vira null', async () => {
  respostas = [{ erro: 'true' }, RUA];
  expect(await buscarCep('99999999')).toBeNull();
  expect((await buscarCep('13560049')).bairro).toBe('Centro');
});
