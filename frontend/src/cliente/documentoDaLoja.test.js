import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { CLASSE, COR_DA_BARRA, useDocumentoDaLoja } from './documentoDaLoja';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

function Loja() { useDocumentoDaLoja(); return null; }

test('na loja o documento fica claro; ao sair, volta o do Gestor', () => {
  document.head.innerHTML = '<meta name="theme-color" content="#111827"><meta name="viewport" content="width=device-width">';
  const root = createRoot(document.createElement('div'));
  act(() => root.render(<Loja />));
  expect(document.documentElement.classList.contains(CLASSE)).toBe(true);
  expect(document.querySelector('meta[name="theme-color"]').content).toBe(COR_DA_BARRA);
  expect(document.querySelector('meta[name="viewport"]').content).toBe('width=device-width, viewport-fit=cover');
  act(() => root.unmount());
  expect(document.documentElement.classList.contains(CLASSE)).toBe(false);
  expect(document.querySelector('meta[name="theme-color"]').content).toBe('#111827');
  expect(document.querySelector('meta[name="viewport"]').content).toBe('width=device-width');
});

test('sem as fontes e o fundo do tema antigo no CSS da loja; fontes só do @fontsource', () => {
  const fs = require('fs'); const path = require('path');
  const css = ['loja-tokens.css', 'emaus-theme.css'].map(f => fs.readFileSync(path.join(__dirname, f), 'utf8')).join('\n');
  expect(css).not.toMatch(/DM Sans|Plus Jakarta|#0f1729|googleapis|gstatic/i);
  expect(css).toMatch(/@fontsource-variable\/bricolage-grotesque/);
  expect(css).toMatch(/@fontsource-variable\/inter/);
  expect(css).toMatch(/html\.loja-documento body/);
});
