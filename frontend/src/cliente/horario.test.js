import { proximaVirada, situacao } from './horario';
import { seloHorario } from './components/LojaCabecalho';
import { storeIsClosed } from './components/StoreStatusBanner';

// O aparelho pode estar em qualquer fuso: o resultado tem que ser o mesmo.
const FUSO = process.env.TZ;
beforeAll(() => { process.env.TZ = 'UTC'; });
afterAll(() => { process.env.TZ = FUSO; });

// Sexta 18/12/2026, abre 19:00 e fecha 01:00 de sábado (São Paulo).
const ABERTA = { store_status: { configured: true, is_open: true, label: 'Aberto agora · fecha amanhã às 01:00',
  closes_at: '2026-12-19T01:00:00-03:00', next_open: null } };
const FECHADA = { store_status: { configured: true, is_open: false, label: 'Fechado agora · abre hoje às 19:00',
  closes_at: null, next_open: '2026-12-18T19:00:00-03:00' } };
const em = (iso) => Date.parse(iso);

test('03h18 com a loja fechada: selo "Fechado", nunca "Aberto agora"', () => {
  expect(seloHorario(FECHADA, em('2026-12-18T03:18:00-03:00'))).toEqual({ aberto: false, texto: 'Fechado' });
  expect(storeIsClosed(FECHADA, em('2026-12-18T03:18:00-03:00'))).toBe(true);
});

test('antes de abrir, aberto, virada da meia-noite e depois de fechar', () => {
  expect(situacao(FECHADA, em('2026-12-18T18:59:00-03:00')).aberto).toBe(false); // antes de abrir
  expect(situacao(FECHADA, em('2026-12-18T19:00:00-03:00')).aberto).toBe(true);  // passou da hora: abre
  expect(situacao(ABERTA, em('2026-12-18T23:59:00-03:00')).aberto).toBe(true);
  expect(situacao(ABERTA, em('2026-12-19T00:30:00-03:00')).aberto).toBe(true);   // depois da meia-noite
  expect(situacao(ABERTA, em('2026-12-19T01:00:00-03:00'))).toEqual({ aberto: false, label: 'Fechado agora' });
});

test('dia fechado (sem próxima abertura) e sem horário cadastrado', () => {
  const semAbertura = { store_status: { configured: true, is_open: false, label: 'Fechado agora', next_open: null } };
  expect(situacao(semAbertura, em('2026-12-21T20:00:00-03:00')).aberto).toBe(false);
  expect(seloHorario({ store_status: { configured: false, is_open: true } })).toBeNull();
  expect(situacao(null)).toBeNull();
});

test('próxima virada: quanto falta para fechar ou abrir', () => {
  expect(proximaVirada(ABERTA, em('2026-12-19T00:59:00-03:00'))).toBe(60000);
  expect(proximaVirada(FECHADA, em('2026-12-18T18:00:00-03:00'))).toBe(3600000);
  expect(proximaVirada({ store_status: { configured: false } })).toBeNull();
});
