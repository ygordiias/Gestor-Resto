import React, { act, useState } from 'react';
import { createRoot } from 'react-dom/client';
import SacolaPage from './SacolaPage';
import { LojaConfigProvider } from '../LojaConfig';
import { FidelidadeProvider, useFidelidade } from '../FidelidadeProvider';

// O Jest do projeto não resolve o react-router-dom v7: a navegação é simulada.
const mockNavigate = jest.fn();
jest.mock('react-router-dom', () => ({ useNavigate: () => mockNavigate }), { virtual: true });

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const LANCHE = {
  key: 'k1', product_id: 'p1', name: 'Sansão', price: 34, quantity: 2, choices: {}, notes: 'sem picles',
  option_names: ['Só o lanche'], accompaniment: 'batata 100 g',
};
const CONFIG = {
  delivery_enabled: true, pickup_enabled: true, address: 'Rua Exemplo, 100',
  delivery_zones: [{ id: 'z1', name: 'Centro', fee: 5 }],
};

// Guarda a sacola como o ClienteApp: clearCart() esvazia e removeLine() tira a linha.
function Sacola({ inicial }) {
  const [cart, setCart] = useState(inicial);
  const total = cart.reduce((s, i) => s + i.price * i.quantity, 0);
  return (
    <LojaConfigProvider>
      <SacolaPage cart={cart} cartTotal={total} clearCart={() => setCart([])}
        removeLine={(key) => setCart(c => c.filter(i => i.key !== key))} replaceLine={() => {}} />
    </LojaConfigProvider>
  );
}

function type(el, value) {
  const proto = el.tagName === 'SELECT' ? window.HTMLSelectElement.prototype : window.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
  el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }));
}

let container;
let root;
let enviado;
let config;

beforeEach(() => {
  window.localStorage.clear();
  mockNavigate.mockClear();
  enviado = null;
  config = CONFIG;
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  global.fetch = jest.fn((url, opts) => {
    if (url.endsWith('/api/public/config')) return Promise.resolve({ ok: true, json: () => Promise.resolve(config) });
    if (url.startsWith('https://viacep')) return Promise.reject(new Error('sem ViaCEP'));
    enviado = JSON.parse(opts.body);
    return Promise.resolve({ ok: true, json: () => Promise.resolve({ tracking_token: 'tok-123', order_code: 'EM-0007' }) });
  });
});

// Nada vem marcado em "Como você quer pagar?": sem escolha no teste, vai de débito.
const confirmar = async () => {
  if (!container.querySelector('input[name="pagamento"]:checked')) await act(async () => { q('pay-debit')?.click(); });
  await act(async () => { q('submit-order').click(); });
};

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  delete global.fetch;
});

const q = (id) => container.querySelector(`[data-testid="${id}"]`);

test('mostra os itens do design: quantidade, escolhas, observação, cortesia e total com a taxa', async () => {
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  const item = q('cart-item-p1');
  expect(item.textContent).toMatch(/2×Sansão/);
  expect(item.textContent).toMatch(/Só o lanche/);
  expect(item.textContent).toMatch(/Obs\.: sem picles/);
  expect(q('cortesia').textContent).toMatch(/2× Batata 100 g · cortesia do pedido direto/);
  expect(q('total').textContent).toMatch(/68,00/);
  await act(async () => { type(q('input-zone'), 'z1'); });
  expect(q('total').textContent).toMatch(/73,00/);
  expect(q('submit-order').textContent).toMatch(/Confirmar pedido · R\$\s73,00/);
});

test('bebida do combo: linha própria ligada ao lanche, com desconto, e vai no pedido', async () => {
  const combo = { id: 'coca', name: 'Coca-Cola lata', menu_price: 7.5, price: 6, on_promo: false };
  await act(async () => { root.render(<Sacola inicial={[{ ...LANCHE, combo }]} />); });
  const linha = q('combo-na-sacola-p1').textContent;
  expect(linha).toContain('2× Combo Sansão: + Coca-Cola lata');
  expect(linha).toMatch(/Desconto do combo: −R\$\s3,00/);
  expect(linha).toMatch(/R\$ 12,00$/);
  await act(async () => { type(q('input-phone'), '(16) 99999-0000'); type(q('input-name'), 'Maria'); q('delivery-retirada').click(); });
  await confirmar();
  expect(enviado.items).toHaveLength(1);
  expect(enviado.items[0].combo_drink_id).toBe('coca');
});

test('entrega: envia rua + complemento, bairro e troco com vírgula; vai para a confirmação', async () => {
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  await act(async () => {
    type(q('input-phone'), '(16) 99999-0000');
    type(q('input-name'), 'Maria');
    type(q('input-address'), 'Rua A, 10');
    type(q('input-complement'), 'apto 2');
    type(q('input-zone'), 'z1');
  });
  await act(async () => { q('pay-cash').click(); });
  await act(async () => { type(q('input-change'), '100,00'); });
  await confirmar();

  expect(enviado).toMatchObject({
    customer_name: 'Maria', delivery_type: 'delivery', address: 'Rua A, 10 — apto 2',
    delivery_zone_id: 'z1', payment_method: 'cash', voucher_brand: null, change_for: 100,
  });
  expect(mockNavigate).toHaveBeenCalledWith('/pedir/acompanhar/tok-123', {
    state: { novo: true, cliente: { customer_name: 'Maria', customer_phone: '(16) 99999-0000' } },
  });
  expect(mockNavigate).not.toHaveBeenCalledWith('/pedir');
});

test('sem bairro não envia e avisa; trocar para retirada dispensa endereço', async () => {
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  await act(async () => { type(q('input-phone'), '16999990000'); type(q('input-name'), 'Ana'); });
  await confirmar();
  expect(q('order-error').textContent).toMatch(/Informe a rua/);
  expect(enviado).toBeNull();

  await act(async () => { q('delivery-retirada').click(); });
  expect(q('pickup-info').textContent).toMatch(/Rua Exemplo, 100/);
  await confirmar();
  expect(enviado).toMatchObject({ delivery_type: 'retirada', address: null, delivery_zone_id: null });
});

test('Remover tira a linha; sacola vazia sem pedido enviado leva ao cardápio', async () => {
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  await act(async () => { q('remove-p1').click(); });
  expect(q('sacola-vazia').textContent).toMatch(/Sua sacola está vazia/);
  await act(async () => { q('ver-cardapio').click(); });
  expect(mockNavigate).toHaveBeenCalledWith('/pedir/cardapio');
});

const SALVO = {
  customer_name: 'Ana', customer_phone: '(16) 98888-0000', address: 'Rua das Flores, 120', complement: 'fundos',
  delivery_zone_id: 'z1', delivery_type: 'delivery',
};

test('por padrão lembra os dados neste aparelho depois do pedido', async () => {
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  expect(q('lembrar').checked).toBe(true);
  await act(async () => {
    type(q('input-phone'), '16999990000'); type(q('input-name'), 'Maria');
    type(q('input-address'), 'Rua B, 5'); type(q('input-zone'), 'z1');
  });
  await confirmar();
  expect(JSON.parse(window.localStorage.getItem('emaus.cliente.v1'))).toMatchObject({
    customer_name: 'Maria', address: 'Rua B, 5', delivery_zone_id: 'z1',
  });
});

test('próximo pedido vem preenchido, com "Entregar no mesmo endereço?" e "Usar outro"', async () => {
  window.localStorage.setItem('emaus.cliente.v1', JSON.stringify(SALVO));
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  expect(q('input-name').value).toBe('Ana');
  expect(q('input-phone').value).toBe('(16) 98888-0000');
  expect(q('endereco-salvo').textContent).toMatch(/Entregar no mesmo endereço\?.*Rua das Flores, 120.*Centro/);
  expect(q('input-complement').value).toBe('fundos');
  expect(q('total').textContent).toMatch(/73,00/);
  await act(async () => { q('alterar-endereco').click(); });
  expect(q('input-address').value).toBe('');
  expect(q('input-complement').value).toBe('');
  await act(async () => { type(q('input-address'), 'Rua Nova'); type(q('input-zone'), 'z1'); });
  await confirmar();
  expect(q('order-error').textContent).toMatch(/Informe o número/);
  await act(async () => { type(q('input-number'), '1'); });
  await confirmar();
  expect(enviado.address).toBe('Rua Nova, 1');
});

test('desmarcar "Lembrar" não guarda nada; "Esquecer meus dados" apaga e limpa os campos', async () => {
  window.localStorage.setItem('emaus.cliente.v1', JSON.stringify(SALVO));
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  await act(async () => { q('esquecer').click(); });
  expect(window.localStorage.getItem('emaus.cliente.v1')).toBeNull();
  expect(q('input-name').value).toBe('');
  expect(q('lembrar').checked).toBe(false);
  await act(async () => {
    type(q('input-phone'), '16999990000'); type(q('input-name'), 'Zé');
    type(q('input-address'), 'Rua C, 9'); type(q('input-zone'), 'z1');
  });
  await confirmar();
  expect(enviado.customer_name).toBe('Zé');
  expect(window.localStorage.getItem('emaus.cliente.v1')).toBeNull();
});

test('telefone: máscara, texto de uso e erro claro embaixo do campo; inválido não envia', async () => {
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  expect(container.textContent).toContain('Usamos só para falar sobre este pedido.');
  await confirmar();
  expect(q('phone-error').textContent).toMatch(/Informe seu WhatsApp ou telefone/);
  expect(document.activeElement).toBe(q('input-phone'));
  await act(async () => { type(q('input-phone'), '1699998888'); });
  expect(q('input-phone').value).toBe('(16) 99998-888');
  expect(q('phone-error').textContent).toMatch(/Confira o telefone/);
  await confirmar();
  expect(enviado).toBeNull();
  await act(async () => { type(q('input-phone'), '16999998888'); });
  expect(q('input-phone').value).toBe('(16) 99999-8888');
  expect(q('phone-error')).toBeNull();
});

test('telefone fica guardado com nome e endereço, e "Esquecer" apaga', async () => {
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  await act(async () => { q('delivery-retirada').click(); });
  await act(async () => { type(q('input-phone'), '16999998888'); type(q('input-name'), 'Ana'); });
  await confirmar();
  expect(JSON.parse(window.localStorage.getItem('emaus.cliente.v1')).customer_phone).toBe('(16) 99999-8888');
  act(() => root.unmount());
  root = createRoot(container);
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  expect(q('input-phone').value).toBe('(16) 99999-8888');
  await act(async () => { q('esquecer').click(); });
  expect(q('input-phone').value).toBe('');
  expect(window.localStorage.getItem('emaus.cliente.v1')).toBeNull();
});

test('guarda o link do pedido mesmo sem "Lembrar"; "Esquecer" apaga os dois', async () => {
  window.localStorage.setItem('emaus.cliente.v1', JSON.stringify(SALVO));
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  await act(async () => { q('lembrar').click(); });
  await confirmar();
  expect(window.localStorage.getItem('emaus.cliente.v1')).toBeNull();
  const [pedido] = JSON.parse(window.localStorage.getItem('emaus.pedidos.v1'));
  expect(pedido).toMatchObject({ token: 'tok-123', codigo: 'EM-0007' });
  expect(Object.keys(pedido).sort()).toEqual(['codigo', 'em', 'token']);

  window.localStorage.setItem('emaus.cliente.v1', JSON.stringify(SALVO));
  act(() => root.unmount());
  root = createRoot(container);
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  expect(q('esquecer').textContent).toBe('Esquecer meus dados e pedidos neste aparelho');
  await act(async () => { q('esquecer').click(); });
  expect(window.localStorage.getItem('emaus.pedidos.v1')).toBeNull();
});

test('Entrega e Retirada sempre visíveis; bairro fora da lista oferece retirada', async () => {
  config = { ...CONFIG, delivery_zones: [{ id: 'z1', name: 'Centro', fee: 5, eta_minutes: 40 }] };
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  expect(q('delivery-delivery').checked).toBe(true);
  expect(q('delivery-retirada')).not.toBeNull();
  await act(async () => { type(q('input-zone'), 'z1'); });
  expect(q('tempo-entrega').textContent).toBe('Tempo estimado para Centro: cerca de 40 min');
  await act(async () => { type(q('input-zone'), 'fora'); });
  expect(q('bairro-fora').textContent).toContain('Não entregamos nesse bairro ainda');
  await act(async () => { q('bairro-fora-retirada').click(); });
  expect(q('delivery-retirada').checked).toBe(true);
  expect(q('delivery-delivery')).not.toBeNull();
  expect(q('total').textContent).toMatch(/68,00/);
});

test('entrega desligada: só retirada, sem os botões', async () => {
  config = { ...CONFIG, delivery_enabled: false };
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  expect(q('delivery-delivery')).toBeNull();
  expect(q('pickup-only')).not.toBeNull();
});

test('mostra quanto falta para o mínimo e o troco que o cliente recebe', async () => {
  config = { ...CONFIG, delivery_min_order: 80, delivery_max_change: 50 };
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  expect(q('falta-minimo').textContent).toContain('Faltam R$ 12,00');
  await act(async () => { type(q('input-zone'), 'z1'); q('pay-cash').click(); });
  await act(async () => { type(q('input-change'), '100'); });
  expect(q('ajuda-troco').textContent).toBe('Seu troco: R$ 27,00. Levamos troco de até R$ 50,00.');
});

test('dia só de delivery: sem retirada, e o pedido vai como entrega mesmo com retirada salva', async () => {
  config = { ...CONFIG, pickup_enabled: false };
  window.localStorage.setItem('emaus.cliente.v1', JSON.stringify({ ...SALVO, delivery_type: 'retirada' }));
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  expect(q('delivery-retirada')).toBeNull();
  expect(q('so-entrega')).not.toBeNull();
  await confirmar();
  expect(enviado).toMatchObject({ delivery_type: 'delivery', address: 'Rua das Flores, 120 — fundos' });
});

test('bairro fora da lista em dia só de delivery não oferece retirada', async () => {
  config = { ...CONFIG, pickup_enabled: false };
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  await act(async () => { type(q('input-phone'), '16999990000'); type(q('input-name'), 'Ana'); type(q('input-address'), 'Rua A, 1'); type(q('input-zone'), 'fora'); });
  expect(q('bairro-fora-retirada')).toBeNull();
  await confirmar();
  expect(q('order-error').textContent).toBe('Não entregamos nesse bairro ainda');
  expect(enviado).toBeNull();
});

test('sem entrega e sem retirada: explica e não envia', async () => {
  config = { ...CONFIG, delivery_enabled: false, pickup_enabled: false };
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  expect(q('sem-formas').textContent).toMatch(/nem com retirada/);
  expect(q('submit-order').disabled).toBe(true);
});

describe('cupom e pontos na sacola', () => {
  const CUPOM = { codigo: 'EMAUS10', titulo: '10%', percentual: 10, minimo: 50 };
  const TROCA = { id: 'r2', nome: 'Amós', pontos: 120, dinheiro: 20, preco: 27.9 };
  let validar; let cabecalhos; let resposta; let eu;
  let fid;
  const Espia = () => { fid = useFidelidade(); return null; };
  const json = (b, status = 200) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(b) });
  const abrir = async (itens) => {
    await act(async () => { root.render(<FidelidadeProvider><Espia /><Sacola inicial={itens} /></FidelidadeProvider>); });
    await act(async () => { q('delivery-retirada').click(); type(q('input-phone'), '16999990000'); type(q('input-name'), 'Ana'); });
  };
  const esperar = () => act(async () => { await new Promise(r => setTimeout(r, 600)); });
  beforeEach(() => {
    validar = () => json({ ok: true });
    resposta = () => json({ tracking_token: 't', order_code: 'E' });
    eu = { telefone_mascarado: '(16) 9****-0000', nome: 'Ana', saldo: 130, extrato: [] };
    window.localStorage.setItem('emaus.pontos.v1', 'tk');
    global.fetch = jest.fn((url, opts) => {
      if (url.endsWith('/config')) return json(config);
      if (url.endsWith('/fidelidade')) return json({ cupons_ativo: true, pontos_ativo: true, pontos_por_real: 1, cupons: [CUPOM], recompensas: [TROCA] });
      if (url.endsWith('/pontos/eu')) return json(eu);
      if (url.endsWith('/pontos/sair')) return json({ ok: true });
      if (url.startsWith('https://viacep')) return json([]);
      if (url.endsWith('/cupom/validar')) return validar();
      enviado = JSON.parse(opts.body); cabecalhos = opts.headers;
      return resposta();
    });
  });

  test('cupom desconta por unidade em centavos, menos do item em promoção; troca soma o dinheiro', async () => {
    const promo = { ...LANCHE, key: 'k2', product_id: 'p2', price: 20, quantity: 1, accompaniment: null, product: { price: 20, original_price: 25 } };
    await abrir([{ ...LANCHE, price: 33.95, product: { price: 33.95 } }, promo]);
    await act(async () => { fid.setCupom(CUPOM); fid.setRecompensa(TROCA); });
    expect(q('desconto').textContent).toBe('− R$ 6,80'); // 33,95 -> 3,40 por unidade, x2
    expect(q('troca-na-sacola').textContent).toMatch(/Amós.*120 pontos.*R\$ 20,00/);
    expect(q('total').textContent).toBe('R$ 101,10');
    expect(q('rende').textContent).toMatch(/rende 101 pontos/);
    expect(q('aviso-valor').textContent).toMatch(/pedido confirmado/);
    await confirmar();
    expect(enviado).toMatchObject({ cupom: 'EMAUS10', recompensa_id: 'r2' });
    expect(cabecalhos['X-Loja-Token']).toBe('tk');
    expect(fid.cupom).toBeNull();
    expect(fid.recompensa).toBeNull();
  });

  const logado = async () => { await act(async () => { root.render(<FidelidadeProvider><Espia /><Sacola inicial={[LANCHE]} /></FidelidadeProvider>); }); };
  const CONTA = { nome: 'Bia Conta', telefone: '16977776666', ultimo_endereco: { address: 'Rua Episcopal, 1800 — apto 3', delivery_zone_id: 'z1' } };

  test('logado: nome, telefone travado e último endereço da conta; o pedido sai com eles', async () => {
    eu = { ...eu, ...CONTA };
    await logado();
    expect(q('input-name').value).toBe('Bia Conta');
    expect(q('input-phone').value).toBe('(16) 97777-6666');
    expect(q('input-phone').readOnly).toBe(true);
    expect(q('endereco-salvo').textContent).toMatch(/mesmo endereço\?Rua Episcopal, 1800Centro/);
    expect(q('input-complement').value).toBe('apto 3');
    await confirmar();
    expect(enviado).toMatchObject({ customer_name: 'Bia Conta', address: 'Rua Episcopal, 1800 — apto 3', delivery_zone_id: 'z1' });
    expect(enviado.customer_phone.replace(/\D/g, '')).toBe('16977776666');
    expect(enviado.mexeu).toBeUndefined();
  });

  test('"Não é você? Sair" limpa tudo da conta, solta o telefone e encerra a sessão', async () => {
    eu = { ...eu, ...CONTA };
    await logado();
    await act(async () => { q('nao-sou-eu').click(); });
    expect(['input-name', 'input-phone', 'input-address', 'input-complement', 'input-zone'].map(id => q(id).value)).toEqual(['', '', '', '', '']);
    expect(q('input-phone').readOnly).toBe(false);
    expect(window.localStorage.getItem('emaus.pontos.v1')).toBeNull();
    expect(global.fetch.mock.calls.some(([url]) => url.endsWith('/pontos/sair'))).toBe(true);
  });

  test('aparelho com dados de outra pessoa: vale a conta; ao sair, voltam os do aparelho', async () => {
    window.localStorage.setItem('emaus.cliente.v1', JSON.stringify(SALVO));
    eu = { ...eu, ...CONTA, ultimo_endereco: null };
    await logado();
    expect(q('input-name').value).toBe('Bia Conta');
    expect(q('endereco-salvo')).toBeNull();
    expect(q('input-address').value).toBe('');
    await act(async () => { q('nao-sou-eu').click(); });
    expect(q('input-phone').value).toBe('(16) 98888-0000');
    expect(q('endereco-salvo').textContent).toMatch(/Rua das Flores, 120/);
  });

  test('o que a pessoa já digitou não é trocado quando a conta chega depois', async () => {
    let soltar; const espera = new Promise(r => { soltar = r; });
    const antes = global.fetch;
    global.fetch = jest.fn((url, opts) => (url.endsWith('/pontos/eu') ? espera.then(() => json({ ...eu, ...CONTA })) : antes(url, opts)));
    await logado();
    await act(async () => { type(q('input-name'), 'Beatriz'); type(q('input-address'), 'Rua Nova, 9'); });
    await act(async () => { soltar(); });
    expect(q('input-phone').value).toBe('(16) 97777-6666');
    expect(q('input-name').value).toBe('Beatriz');
    expect(q('input-address').value).toBe('Rua Nova, 9');
  });

  test('abaixo do mínimo, ou recusado para o telefone, o cupom não entra no pedido', async () => {
    await abrir([{ ...LANCHE, quantity: 1 }]);
    await act(async () => { fid.setCupom(CUPOM); });
    expect(q('sacola-cupom').textContent).toMatch(/Faltam R\$ 16,00 para valer/);
    expect(q('desconto')).toBeNull();
    act(() => root.unmount()); root = createRoot(container);
    validar = () => json({ detail: 'Este telefone já usou este cupom' }, 400);
    await abrir([LANCHE]);
    await act(async () => { fid.setCupom(CUPOM); });
    await esperar();
    expect(q('sacola-cupom').textContent).toMatch(/já usou este cupom/);
    await confirmar();
    expect(enviado.cupom).toBeUndefined();
    expect(enviado.recompensa_id).toBeUndefined();
    expect(cabecalhos['X-Loja-Token']).toBe('tk'); // vai sempre: é o que confirma o cadastro pendente
  });

  test('servidor de cupom fora não atrapalha; recusa do pedido mantém a sacola', async () => {
    validar = () => Promise.reject(new Error('x'));
    resposta = () => json({ detail: 'Saldo de pontos insuficiente' }, 400);
    await abrir([LANCHE]);
    await act(async () => { fid.setCupom(CUPOM); });
    await esperar();
    expect(q('desconto').textContent).toBe('− R$ 6,80');
    await confirmar();
    expect(q('order-error').textContent).toBe('Saldo de pontos insuficiente');
    expect(q('cart-item-p1')).not.toBeNull();
    expect(fid.cupom).not.toBeNull();
  });
});

test('pagamento: nada marcado, Pix escondido pela chave, voucher pede a bandeira', async () => {
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  expect(q('pay-pix_online')).toBeNull();
  expect(container.querySelector('input[name="pagamento"]:checked')).toBeNull();
  await act(async () => { type(q('input-phone'), '16999990000'); type(q('input-name'), 'Ana'); type(q('input-address'), 'Rua A, 10'); type(q('input-zone'), 'z1'); });
  await act(async () => { q('submit-order').click(); });
  expect(q('order-error').textContent).toBe('Escolha a forma de pagamento');
  await act(async () => { q('pay-voucher').click(); });
  await act(async () => { q('submit-order').click(); });
  expect(q('order-error').textContent).toBe('Escolha a bandeira do voucher');
  expect(enviado).toBeNull();
  await act(async () => { q('bandeira-vr').click(); });
  await act(async () => { q('submit-order').click(); });
  expect(enviado).toMatchObject({ payment_method: 'voucher', voucher_brand: 'vr', change_for: null });
});

test('chave ligada: Pix aparece em "Pagar agora, online", e cartão nunca é online', async () => {
  config = { ...CONFIG, online_pix_enabled: true };
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  const antesDaEntrega = container.textContent.split('Pagar na entrega')[0];
  expect(antesDaEntrega).toMatch(/Pagar agora, onlinePix/);
  expect(antesDaEntrega).not.toMatch(/Cartão/);
  expect(q('pay-pix')).not.toBeNull(); // o Pix na maquininha continua como opção
});

test('Pix na hora: QR na maquininha, com o nome certo na entrega e na retirada', async () => {
  await act(async () => { root.render(<Sacola inicial={[LANCHE]} />); });
  expect(container.textContent).toContain('Pix na entrega (QR na maquininha)');
  await act(async () => { q('delivery-retirada').click(); });
  expect(container.textContent).toContain('Pix na retirada (QR na maquininha)');
  await act(async () => { type(q('input-phone'), '16999990000'); type(q('input-name'), 'Ana'); q('pay-pix').click(); });
  await act(async () => { q('submit-order').click(); });
  expect(enviado).toMatchObject({ payment_method: 'pix', voucher_brand: null, change_for: null });
});
