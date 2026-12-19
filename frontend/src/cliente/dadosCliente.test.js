import { aoMudar, enderecoResumo, esquecerDados, lerDados, primeiroNome, salvarDados } from './dadosCliente';

beforeEach(() => window.localStorage.clear());

const form = {
  customer_name: ' Ana Souza ', customer_phone: '(16) 99999-0000', address: 'Rua A, 10', complement: 'apto 2',
  delivery_zone_id: 'z1', delivery_type: 'delivery', payment_method: 'cash', change_for: '50',
};

test('guarda só nome, celular, endereço, bairro e tipo; pagamento e troco não', () => {
  salvarDados(form);
  expect(lerDados()).toEqual({
    customer_name: 'Ana Souza', customer_phone: '(16) 99999-0000', address: 'Rua A, 10', complement: 'apto 2',
    delivery_zone_id: 'z1', delivery_type: 'delivery',
  });
  expect(window.localStorage.getItem('emaus.cliente.v1')).not.toMatch(/cash|50/);
});

test('esquecer apaga e avisa quem acompanha; valor estragado vira "sem dados"', () => {
  const visto = [];
  const parar = aoMudar((d) => visto.push(d));
  salvarDados(form);
  esquecerDados();
  parar();
  expect(lerDados()).toBeNull();
  expect(visto[0].customer_name).toBe('Ana Souza');
  expect(visto[1]).toBeNull();
  window.localStorage.setItem('emaus.cliente.v1', '{estragado');
  expect(lerDados()).toBeNull();
});

test('"Olá, Ana" e o resumo do endereço com o bairro', () => {
  expect(primeiroNome(' Ana  Souza')).toBe('Ana');
  const zonas = [{ id: 'z1', name: 'Centro' }];
  expect(enderecoResumo({ address: 'Rua A, 10', delivery_zone_id: 'z1' }, zonas)).toBe('Rua A, 10 · Centro');
  expect(enderecoResumo({ address: 'Rua A, 10', delivery_zone_id: 'sumiu' }, zonas)).toBe('Rua A, 10');
  expect(enderecoResumo({ delivery_type: 'retirada' }, zonas)).toBe('Retirada no balcão');
  expect(enderecoResumo(null, zonas)).toBe('');
});
