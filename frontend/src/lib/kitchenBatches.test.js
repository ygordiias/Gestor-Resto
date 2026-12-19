import { batchItemFilter, batchLines, batchTiming, byOldest, splitBatches } from './kitchenBatches';

const T = Date.parse('2026-12-18T22:40:00Z'); // 19:40 em São Paulo
const min = (n) => new Date(T + n * 60000).toISOString();
const food = (item) => item.type === 'food';
const item = (id, sent, extra) => ({ id, type: 'food', status: 'pending', product_name: id, sent_to_kitchen_at: sent, ...extra });
const mesa = (items, extra) => ({ id: 'o1', table_number: 5, created_at: min(-40), items, ...extra });
const tempos = (batches, now = T) => batches.map(b => batchTiming(b, now).elapsed / 60);

test('mesa com lanche novo 40 min depois: dois lotes, cada um com o seu tempo', () => {
  const batches = splitBatches(mesa([item('a', min(-40)), item('b', min(0))]), food);
  expect(tempos(batches)).toEqual([40, 0]);
  expect(batches.map(b => batchTiming(b, T).late)).toEqual([true, false]);
  expect(batchLines(batches[1], T)).toEqual(['Enviado às 19:40 · envio 2 de 2']);
});

test('itens do mesmo envio ficam juntos; outro setor não conta', () => {
  const batches = splitBatches(mesa([item('a', min(0)), item('b', min(0)), item('c', min(5), { type: 'drink' })]), food);
  expect(batches).toHaveLength(1);
  expect(batches[0]).toMatchObject({ number: 1, total: 1 });
});

test('limites: 30 min mesa, 45 min delivery, atenção em 70%', () => {
  const [m] = splitBatches(mesa([item('a', min(0))]), food);
  const [d] = splitBatches(mesa([item('a', min(0))], { source: 'online' }), food);
  const em = (b, n) => { const t = batchTiming(b, T + n * 60000 + 1000); return t.late ? 'atrasado' : t.warning ? 'atenção' : 'ok'; };
  expect([em(m, 20), em(m, 21), em(m, 30)]).toEqual(['ok', 'atenção', 'atrasado']);
  expect([em(d, 30), em(d, 32), em(d, 45)]).toEqual(['ok', 'atenção', 'atrasado']);
});

test('plataforma: conta da entrada no Gestor e mostra os dois horários', () => {
  const [b] = splitBatches(mesa([item('a', min(0))], { source: 'online', external_created_at_utc: min(-38) }), food);
  expect(batchTiming(b, T).elapsed).toBe(0);
  expect(batchLines(b, T)).toEqual(['Entrou no Gestor às 19:40', 'Cliente pediu no app às 19:02']);
});

test('pedido antigo sem o campo: hora do item, depois a do pedido, sempre "estimado"', () => {
  const velho = (id, created) => ({ id, type: 'food', status: 'pending', created_at: created });
  const perto = new Date(T + 3).toISOString();
  const batches = splitBatches(mesa([velho('a', min(0)), velho('b', perto), velho('c', undefined)]), food);
  expect(batches.map(b => b.items.map(i => i.id))).toEqual([['c'], ['a', 'b']]);
  expect(tempos(batches)).toEqual([40, 0]);
  expect(batchLines(batches[1], T)[0]).toBe('Enviado às 19:40 (estimado) · envio 2 de 2');
  const semHora = splitBatches({ id: 'x', items: [velho('a')] }, food)[0];
  expect(batchTiming(semHora, T).elapsed).toBe(0);
  expect(batchLines(semHora, T)).toEqual([]);
});

test('cancelar um envio não muda a chave, o tempo nem o número do outro', () => {
  const antes = splitBatches(mesa([item('a', min(-20)), item('b', min(0))]), food)[1];
  const depois = splitBatches(mesa([item('a', min(-20), { status: 'cancelled' }), item('b', min(0))]), food)[1];
  expect([depois.key, depois.at, depois.number]).toEqual([antes.key, antes.at, antes.number]);
});

test('mais antigo primeiro, entre comandas', () => {
  const a = splitBatches(mesa([item('a', min(-40)), item('b', min(0))]), food);
  const b = splitBatches({ ...mesa([item('c', min(-10))]), id: 'o2' }, food);
  expect([...a, ...b].sort(byOldest).map(x => x.items[0].id)).toEqual(['a', 'c', 'b']);
});

test('observação de item só no lote dele', () => {
  const [a, b] = splitBatches(mesa([item('a', min(-40)), item('b', min(0))]), food);
  expect([a, b].map(x => batchItemFilter(x, food)(x.order.items[1]))).toEqual([false, true]);
});

test('virada do dia e fuso: mostra a data de São Paulo quando não é hoje', () => {
  const [b] = splitBatches(mesa([item('a', '2026-12-19T02:50:00Z')]), food); // 23:50 do dia 18
  expect(batchLines(b, Date.parse('2026-12-19T03:10:00Z'))[0]).toMatch(/18\/12.*23:50/);
  expect(batchTiming(b, Date.parse('2026-12-19T03:10:00Z')).elapsed).toBe(1200);
});
