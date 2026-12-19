import { buildProductPayload, parseMoney } from './productForm';

const base = { name: 'X-Burguer', category_id: 'c1', price: '30', cost: '', site_price: '' };

test('"38,90" salva 38.9 no preço, no custo e no preço do site', () => {
  const { data, error } = buildProductPayload({ ...base, price: '38,90', cost: '12,5', site_price: '41,90' });
  expect(error).toBeUndefined();
  expect(data.price).toBe(38.9);
  expect(data.cost).toBe(12.5);
  expect(data.site_price).toBe(41.9);
});

test('ponto também funciona; custo e preço do site vazios viram 0 e null', () => {
  const { data } = buildProductPayload({ ...base, price: '38.90' });
  expect(data.price).toBe(38.9);
  expect(data.cost).toBe(0);
  expect(data.site_price).toBeNull();
  expect(data.site_side_product_id).toBeNull();
});

test('preço zero, negativo ou com texto é recusado', () => {
  for (const price of ['0', '0,00', '-5', 'abc', '38,9,0', '']) {
    expect(buildProductPayload({ ...base, price }).error).toMatch(/Preço de venda inválido/);
  }
});

test('custo zero é aceito; custo negativo ou com texto é recusado', () => {
  expect(buildProductPayload({ ...base, cost: '0' }).data.cost).toBe(0);
  expect(buildProductPayload({ ...base, cost: '-1' }).error).toMatch(/Custo inválido/);
  expect(buildProductPayload({ ...base, cost: '12x' }).error).toMatch(/Custo inválido/);
});

test('preço do site zero é recusado', () => {
  expect(buildProductPayload({ ...base, site_price: '0' }).error).toMatch(/Preço no site inválido/);
});

test('parseMoney', () => {
  expect(parseMoney(' 7,5 ')).toBe(7.5);
  expect(parseMoney(10)).toBe(10);
  expect(parseMoney('')).toBeNull();
  expect(parseMoney(null)).toBeNull();
});

test('destaque no site: liga com o texto do selo; desligado não guarda selo', () => {
  const ligado = buildProductPayload({ ...base, site_featured: true, site_featured_label: '  PROMOÇÃO   DO DIA ' }).data;
  expect(ligado.site_featured).toBe(true);
  expect(ligado.site_featured_label).toBe('PROMOÇÃO DO DIA');
  expect(buildProductPayload({ ...base, site_featured: true, site_featured_label: '' }).data.site_featured_label).toBeNull();
  const desligado = buildProductPayload({ ...base, site_featured: false, site_featured_label: 'NOVO' }).data;
  expect(desligado.site_featured).toBe(false);
  expect(desligado.site_featured_label).toBeNull();
});

test('selo do destaque com mais de 20 letras é recusado', () => {
  expect(buildProductPayload({ ...base, site_featured: true, site_featured_label: 'X'.repeat(21) }).error)
    .toMatch(/no máximo 20 letras/);
});

test('mostrar na loja online: ligado por padrão, desligado só de propósito', () => {
  expect(buildProductPayload(base).data.site_visible).toBe(true);
  expect(buildProductPayload({ ...base, site_visible: true }).data.site_visible).toBe(true);
  expect(buildProductPayload({ ...base, site_visible: false }).data.site_visible).toBe(false);
});
