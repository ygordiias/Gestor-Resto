// Enquanto a loja (/pedir) está na tela, o documento inteiro (html, body, barra de rolagem,
// cor da barra do navegador no celular) usa o visual claro da loja, não o tema escuro do Gestor.
// Ao sair da loja, tudo volta como estava.
import { useEffect } from 'react';

export const CLASSE = 'loja-documento';
export const COR_DA_BARRA = '#FFFAF5';

export function useDocumentoDaLoja() {
  useEffect(() => {
    const html = document.documentElement;
    html.classList.add(CLASSE);
    let meta = document.querySelector('meta[name="theme-color"]');
    const criada = !meta;
    if (criada) { meta = document.createElement('meta'); meta.name = 'theme-color'; document.head.appendChild(meta); }
    const anterior = meta.getAttribute('content');
    meta.setAttribute('content', COR_DA_BARRA);
    return () => {
      html.classList.remove(CLASSE);
      if (criada) meta.remove(); else meta.setAttribute('content', anterior);
    };
  }, []);
}
