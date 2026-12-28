import { acharBairro, chaveDoBairro } from './bairros';

const zonas = ['Centro', 'Jardim Paulista', 'Jardim Paulistano', 'Vila Prado', 'Vila Nery', 'Parque Santa Mônica', 'Jardim Santa Maria', 'Jardim Santa Maria II',
  'Arnon de Mello (São Carlos V)', 'Azulville I', 'Azulville 2', 'Vila Monteiro (Gleba I)', 'Vila Monteiro (Gleba II)', 'Tutoya do Vale', 'Jardim Bela Vista', 'Vila Bela Vista']
  .map((name, i) => ({ id: `z${i}`, name, fee: 8.5 }));
const achar = (nome) => acharBairro(nome, zonas).zona?.name ?? null;

test.each([
  ['CENTRO', 'Centro'], ['Jd. Paulista', 'Jardim Paulista'], ['jd paulistano', 'Jardim Paulistano'], ['Vl. Prado', 'Vila Prado'],
  ['VL NERY', 'Vila Nery'], ['Pq. Santa Monica', 'Parque Santa Mônica'], ['Pq Sta. Mônica', 'Parque Santa Mônica'],
  ['Jardim Santa Maria 2', 'Jardim Santa Maria II'], ['Azulville II', 'Azulville 2'], ['Azulville 1', 'Azulville I'],
  ['Jardim São Carlos 5', 'Arnon de Mello (São Carlos V)'], ['Loteamento Tutoya do Vale', 'Tutoya do Vale'],
])('%s casa com %s', (nome, esperado) => expect(achar(nome)).toBe(esperado));

test('não casa bairro diferente de nome parecido', () => {
  expect(achar('Vila Paulista')).toBeNull();
  expect(achar('Jardim Santa Maria III')).toBeNull();
  expect(achar('Parque Itaipu')).toBeNull();
  expect(achar('')).toBeNull();
  expect(acharBairro('Centro', undefined).zona).toBeNull();
});

test('dois possíveis: não escolhe pelo cliente', () => {
  expect(acharBairro('Vila Monteiro', zonas)).toEqual({ zona: null, duvida: true });
  expect(acharBairro('Bela Vista', zonas)).toEqual({ zona: null, duvida: true });
  expect(chaveDoBairro(' Jd.  São  José ')).toBe('jardim sao jose');
});
