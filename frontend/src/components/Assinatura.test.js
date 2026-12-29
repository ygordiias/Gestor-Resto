import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import fs from 'fs';
import path from 'path';
import Assinatura from './Assinatura';
import FooterTecnoDias from '../cliente/components/FooterTecnoDias';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const texto = elemento => {
  const caixa = document.createElement('div');
  const root = createRoot(caixa);
  act(() => root.render(elemento));
  const lido = caixa.textContent.trim();
  act(() => root.unmount());
  return lido;
};

test('rodapé do site de pedidos e do Gestor', () => {
  expect(texto(<FooterTecnoDias />)).toBe('Desenvolvido por Tecno Dias');
  expect(texto(<Assinatura />)).toBe('Gestor Restô · Desenvolvido por Tecno Dias');
});

test('nenhuma tela, HTML ou manifesto usa a assinatura antiga', () => {
  const antiga = /made in|criado e desenvolvido|(?<!Footer)TecnoDias/i;
  const arquivos = pasta => fs.readdirSync(pasta, { withFileTypes: true }).flatMap(a => {
    const caminho = path.join(pasta, a.name);
    return a.isDirectory() ? arquivos(caminho) : [caminho];
  });
  const raiz = path.resolve(__dirname, '../..');
  const errados = ['src', 'public'].flatMap(p => arquivos(path.join(raiz, p)))
    .filter(a => /\.(js|jsx|html|json|css|webmanifest)$/.test(a) && a !== __filename)
    .filter(a => antiga.test(fs.readFileSync(a, 'utf8').replace(/footer-tecnodias/g, '')));
  expect(errados).toEqual([]);
});
