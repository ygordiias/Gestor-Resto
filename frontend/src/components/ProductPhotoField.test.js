import React, { act, useState } from 'react';
import { createRoot } from 'react-dom/client';
import ProductPhotoField from './ProductPhotoField';
import { productsAPI } from '../lib/api';
import { bytesDoDataUrl, erroDoEnvio, prepararFoto, tamanhoReduzido, MSG } from '../lib/fotoProduto';

jest.mock('../lib/api', () => ({ productsAPI: { uploadImage: jest.fn() }, productImageUrl: (id) => `https://api/api/public/imagens/${id}` }));
jest.mock('./ui/button', () => ({ Button: ({ variant, size, ...p }) => <button {...p} /> }));
jest.mock('./ui/input', () => ({ Input: (p) => <input {...p} /> }));
jest.mock('./ui/label', () => ({ Label: (p) => <label {...p} /> }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ctx = { drawImage: jest.fn(), fillRect: jest.fn() };
let geraWebp;
let kb;
let abre;
const ImageOriginal = global.Image;
const original = { getContext: HTMLCanvasElement.prototype.getContext, toDataURL: HTMLCanvasElement.prototype.toDataURL };
beforeEach(() => {
  jest.clearAllMocks();
  geraWebp = true; kb = () => 100; abre = true;
  URL.createObjectURL = () => 'blob:x';
  URL.revokeObjectURL = jest.fn();
  global.Image = class { set src(_) { this.naturalWidth = 3000; this.naturalHeight = 4000; setTimeout(() => (abre ? this.onload() : this.onerror()), 0); } };
  HTMLCanvasElement.prototype.getContext = () => ctx;
  HTMLCanvasElement.prototype.toDataURL = function toDataURL(tipo, q) {
    const real = tipo === 'image/webp' && !geraWebp ? 'image/png' : tipo;
    return `data:${real};base64,${'A'.repeat(Math.ceil((kb(q, this.width) * 1000 * 4) / 3 / 4) * 4)}`;
  };
});
afterAll(() => { global.Image = ImageOriginal; Object.assign(HTMLCanvasElement.prototype, original); });
const foto = (tipo = 'image/jpeg') => new File(['x'], 'foto.jpg', { type: tipo });

test('reduz para 1500 no lado maior, sem aumentar', () => {
  expect(tamanhoReduzido(4000, 3000)).toEqual({ largura: 1500, altura: 1125 });
  expect(tamanhoReduzido(800, 600)).toEqual({ largura: 800, altura: 600 });
  expect(bytesDoDataUrl('data:x;base64,QUJD')).toBe(3);
  expect(bytesDoDataUrl('data:x;base64,QQ==')).toBe(1);
});

test('webp; jpeg quando o navegador não gera; aperta a qualidade até caber', async () => {
  expect(await prepararFoto(foto())).toMatch(/^data:image\/webp/);
  expect(ctx.drawImage).toHaveBeenCalledWith(expect.anything(), 0, 0, 1125, 1500);
  geraWebp = false;
  expect(await prepararFoto(foto())).toMatch(/^data:image\/jpeg/);
  geraWebp = true;
  kb = (q) => q * 900;
  expect(bytesDoDataUrl(await prepararFoto(foto()))).toBeLessThanOrEqual(490000);
  kb = () => 900;
  await expect(prepararFoto(foto())).rejects.toThrow(MSG.reduzir);
});

test('erros claros', async () => {
  await expect(prepararFoto(foto('application/pdf'))).rejects.toThrow(MSG.tipo);
  abre = false;
  await expect(prepararFoto(foto())).rejects.toThrow(MSG.abrir);
  expect(erroDoEnvio({ isAxiosError: true })).toMatch(/sem conexão/);
  expect(erroDoEnvio({ response: { status: 400, data: { detail: 'Arquivo não é foto' } } })).toBe('Arquivo não é foto');
  expect(erroDoEnvio({ response: { status: 404, data: { detail: 'Not Found' } } })).toMatch(/ainda não aceita/);
});

describe('na tela', () => {
  let container;
  let root;
  const q = (id) => container.querySelector(`[data-testid="${id}"]`);
  function Tela() { const [v, setV] = useState('https://antiga/x.jpg'); return <ProductPhotoField value={v} onChange={setV} />; }
  const enviar = async () => {
    Object.defineProperty(q('product-photo-file'), 'files', { value: [foto()], configurable: true });
    await act(async () => {
      q('product-photo-file').dispatchEvent(new Event('change', { bubbles: true }));
      await new Promise((r) => { setTimeout(r, 20); });
    });
  };
  beforeEach(() => { container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container); act(() => root.render(<Tela />)); });
  afterEach(() => { act(() => root.unmount()); container.remove(); });

  test('envia, preenche o link e mostra a prévia', async () => {
    productsAPI.uploadImage.mockResolvedValue({ data: { id: 'abc' } });
    await enviar();
    expect(productsAPI.uploadImage.mock.calls[0][0]).toMatch(/^data:image\/webp;base64,/);
    expect(q('product-image-url').value).toBe('https://api/api/public/imagens/abc');
    expect(q('product-photo-preview').getAttribute('src')).toBe('https://api/api/public/imagens/abc');
    expect(q('product-photo-ok').textContent).toContain('Toque em Salvar');
  });

  test('servidor recusou: mostra o motivo e mantém a foto antiga', async () => {
    productsAPI.uploadImage.mockRejectedValue({ response: { status: 400, data: { detail: 'Foto acima de 500 KB' } } });
    await enviar();
    expect(q('product-photo-error').textContent).toContain('Foto acima de 500 KB');
    expect(q('product-image-url').value).toBe('https://antiga/x.jpg');
  });
});
