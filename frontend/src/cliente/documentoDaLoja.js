// Enquanto a loja (/pedir) está na tela, o documento inteiro (html, body, barra de rolagem,
// cor da barra do navegador no celular) usa o visual claro da loja, não o tema escuro do Gestor.
// Também troca a identidade do app instalado: pelo /pedir instala o EMAÚS, pelo resto o Gestor.
// Ao sair da loja, tudo volta como estava.
import { useEffect } from 'react';
import { lojaNaRaiz } from '../lib/enderecoDaLoja';

export const CLASSE = 'loja-documento';
export const COR_DA_BARRA = '#FFFAF5';

// Quem instala pela loja ganha o app do EMAÚS (abre em /pedir), não o do Gestor.
// O HTML do /pedir já vem assim do servidor (plugins/html-da-loja), que é o que o iPhone lê. Aqui
// cobre quem chega à loja por outra página. Último valor: o do Gestor (public/index.html), que volta
// na saída mesmo quando a página abriu direto no /pedir; null = o Gestor não tem a tag.
const identidade = () => [
  ['meta[name="theme-color"]', 'content', COR_DA_BARRA, '#111827'],
  ['link[rel="manifest"]', 'href', lojaNaRaiz() ? '/emaus-manifest.json' : '/pedir-manifest.json', '/manifest.json'],
  ['link[rel="apple-touch-icon"]', 'href', '/pedir-icones/apple-touch-icon.png', null],
  ['meta[name="apple-mobile-web-app-title"]', 'content', 'EMAÚS', 'Gestor Restô'],
  // No iPhone, "black-translucent" deixaria o relógio branco sobre o fundo claro da loja.
  ['meta[name="apple-mobile-web-app-status-bar-style"]', 'content', 'default', 'black-translucent'],
  ...[16, 32, 48].map(n => [`link[rel="icon"][sizes="${n}x${n}"]`, 'href', `/pedir-icones/favicon-${n}.png`, null]),
];

// Põe o valor na tag do seletor, criando se faltar; null tira a tag.
function porTag(seletor, atributo, valor) {
  let el = document.head.querySelector(seletor);
  if (valor === null) { el?.remove(); return; }
  if (!el) {
    el = document.createElement(seletor.split('[')[0]);
    for (const [, nome, v] of seletor.matchAll(/\[([\w-]+)="([^"]*)"\]/g)) el.setAttribute(nome, v);
    document.head.appendChild(el);
  }
  el.setAttribute(atributo, valor);
}

export function useDocumentoDaLoja() {
  useEffect(() => {
    const html = document.documentElement;
    html.classList.add(CLASSE);
    // Sem viewport-fit=cover o iPhone responde 0 em env(safe-area-inset-*), e a barra de abas perde o espaço.
    const tela = document.querySelector('meta[name="viewport"]');
    const telaAntes = tela?.getAttribute('content');
    if (tela && !/viewport-fit/.test(telaAntes)) tela.setAttribute('content', `${telaAntes}, viewport-fit=cover`);
    const tags = identidade();
    tags.forEach(([seletor, atributo, daLoja]) => porTag(seletor, atributo, daLoja));
    return () => {
      tags.forEach(([seletor, atributo, , doGestor]) => porTag(seletor, atributo, doGestor));
      tela?.setAttribute('content', telaAntes);
      html.classList.remove(CLASSE);
    };
  }, []);
}
