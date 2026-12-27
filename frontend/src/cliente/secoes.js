// Cardápio em seções, na ordem das categorias do Gestor, e a seção visível ao rolar.
import { useCallback, useEffect, useRef, useState } from 'react';
import { menosMovimento } from './components/CategoriaNav';

export const OUTROS = { id: 'outros', name: 'Outros' };

export function montarSecoes(products, categories) {
  const conhecidas = new Set(categories.map(c => c.id));
  const secoes = categories.map(c => ({ ...c, produtos: products.filter(p => p.category_id === c.id) }));
  // Produto cuja categoria foi apagada no Gestor: continua à venda, no fim.
  secoes.push({ ...OUTROS, produtos: products.filter(p => !conhecidas.has(p.category_id)) });
  return secoes.filter(s => s.produtos.length > 0);
}

// Foto do atalho da categoria: a do primeiro produto que tem foto (sem nenhuma, o logo).
export const fotoDaCategoria = (produtos) => (produtos || []).find(p => p.image_url)?.image_url || null;

export const idDaSecao = (id) => `secao-${id}`;

// { ativa, irPara }: ao tocar, o destaque vai direto para a categoria tocada e não fica
// pulando pelas do caminho; volta a acompanhar a rolagem quando a pessoa rola a tela.
export function useSecaoVisivel(ids, topo = 72) {
  const [ativa, setAtiva] = useState(null);
  const tocada = useRef(null);
  const chave = ids.join('|');

  useEffect(() => {
    if (!ids.length || typeof IntersectionObserver === 'undefined') return undefined;
    const visiveis = new Set();
    const obs = new IntersectionObserver((entradas) => {
      entradas.forEach(e => (e.isIntersecting ? visiveis.add(e.target.id) : visiveis.delete(e.target.id)));
      const primeira = ids.find(id => visiveis.has(idDaSecao(id)));
      if (primeira !== undefined && !tocada.current) setAtiva(primeira);
    }, { rootMargin: `-${topo}px 0px -50% 0px` }); // faixa logo abaixo da barra presa no topo
    ids.forEach(id => { const el = document.getElementById(idDaSecao(id)); if (el) obs.observe(el); });
    const soltar = () => { tocada.current = null; };
    // scrollend: a rolagem até a seção tocada terminou (vale também para quem arrasta a barra do navegador).
    const eventos = ['wheel', 'touchmove', 'keydown', 'scrollend'];
    eventos.forEach(e => window.addEventListener(e, soltar, { passive: true }));
    // No fim da página a última seção pode ser curta demais para chegar à faixa: vale ela.
    const fim = () => {
      const h = document.documentElement;
      if (!tocada.current && window.scrollY > 0 && window.innerHeight + window.scrollY >= h.scrollHeight - 4) setAtiva(ids[ids.length - 1]);
    };
    window.addEventListener('scroll', fim, { passive: true });
    return () => {
      obs.disconnect();
      eventos.forEach(e => window.removeEventListener(e, soltar));
      window.removeEventListener('scroll', fim);
    };
  }, [chave, topo]); // eslint-disable-line react-hooks/exhaustive-deps

  const irPara = useCallback((id, semAnimar = false) => {
    tocada.current = id;
    setAtiva(id);
    document.getElementById(idDaSecao(id))?.scrollIntoView?.({ behavior: semAnimar || menosMovimento() ? 'auto' : 'smooth', block: 'start' });
  }, []);

  return { ativa: ids.includes(ativa) ? ativa : ids[0], irPara };
}
