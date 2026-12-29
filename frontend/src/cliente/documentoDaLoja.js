// Enquanto a loja (/pedir) está na tela, o documento inteiro (html, body, barra de rolagem,
// cor da barra do navegador no celular) usa o visual claro da loja, não o tema escuro do Gestor.
// Também troca a identidade do app instalado: pelo /pedir instala o EMAÚS, pelo resto o Gestor.
// Ao sair da loja, tudo volta como estava.
import { useEffect } from 'react';

export const CLASSE = 'loja-documento';
export const COR_DA_BARRA = '#FFFAF5';

// Quem instala pela loja ganha o app do EMAÚS (abre em /pedir), não o do Gestor.
const APP_DA_LOJA = [
  ['link', 'rel', 'manifest', 'href', '/pedir-manifest.json'],
  ['link', 'rel', 'apple-touch-icon', 'href', '/pedir-icones/apple-touch-icon.png'],
  ['meta', 'name', 'apple-mobile-web-app-title', 'content', 'EMAÚS'],
  // No iPhone, "black-translucent" deixaria o relógio branco sobre o fundo claro da loja.
  ['meta', 'name', 'apple-mobile-web-app-status-bar-style', 'content', 'default'],
];

// Favicon do EMAÚS só na loja. O Gestor não tem tag de favicon, então estas entram e saem inteiras.
const FAVICONS = [16, 32, 48];

function porFavicon(lado) {
  const el = document.createElement('link');
  el.rel = 'icon';
  el.type = 'image/png';
  el.setAttribute('sizes', `${lado}x${lado}`);
  el.setAttribute('href', `/pedir-icones/favicon-${lado}.png`);
  document.head.appendChild(el);
  return () => el.remove();
}

// Põe o valor da loja na tag (cria se faltar) e devolve a função que desfaz.
function trocarTag([tag, chave, nome, atributo, valor]) {
  let el = document.head.querySelector(`${tag}[${chave}="${nome}"]`);
  const criada = !el;
  if (criada) { el = document.createElement(tag); el.setAttribute(chave, nome); }
  const antes = el.getAttribute(atributo);
  el.setAttribute(atributo, valor);
  if (criada) document.head.appendChild(el);
  return () => (criada ? el.remove() : el.setAttribute(atributo, antes));
}

export function useDocumentoDaLoja() {
  useEffect(() => {
    const html = document.documentElement;
    html.classList.add(CLASSE);
    let meta = document.querySelector('meta[name="theme-color"]');
    const criada = !meta;
    if (criada) { meta = document.createElement('meta'); meta.name = 'theme-color'; document.head.appendChild(meta); }
    const anterior = meta.getAttribute('content');
    meta.setAttribute('content', COR_DA_BARRA);
    // Sem viewport-fit=cover o iPhone responde 0 em env(safe-area-inset-*), e a barra de abas perde o espaço.
    const tela = document.querySelector('meta[name="viewport"]');
    const telaAntes = tela?.getAttribute('content');
    if (tela && !/viewport-fit/.test(telaAntes)) tela.setAttribute('content', `${telaAntes}, viewport-fit=cover`);
    const desfazer = [...APP_DA_LOJA.map(trocarTag), ...FAVICONS.map(porFavicon)];
    return () => {
      desfazer.forEach(fn => fn());
      tela?.setAttribute('content', telaAntes);
      html.classList.remove(CLASSE);
      if (criada) meta.remove(); else meta.setAttribute('content', anterior);
    };
  }, []);
}
