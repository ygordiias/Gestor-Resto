// Barra principal da loja: embaixo no celular, no topo no computador. Aba atual com fundo, negrito e aria-current.
import React from 'react';
import { useNavigate } from 'react-router-dom';
import { loja } from '../rotas';

export const ABAS = [
  { id: 'inicio', nome: 'Início', caminho: '', d: 'M4 11l8-7 8 7v9h-5v-6H9v6H4z' },
  { id: 'cardapio', nome: 'Cardápio', caminho: '/cardapio', d: 'M4 10c0-4 4-6 8-6s8 2 8 6zM3 14h18M5 18h14a1 1 0 01-1 2H6a1 1 0 01-1-2z' },
  { id: 'cupons', nome: 'Cupons', caminho: '/cupons', d: 'M3 6h18v4a2 2 0 000 4v4H3v-4a2 2 0 000-4zM14 6v2M14 11v2M14 16v2' },
  { id: 'pontos', nome: 'Pontos', caminho: '/pontos', d: 'M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z' },
  { id: 'sacola', nome: 'Sacola', caminho: '/carrinho', d: 'M5 8h14l1 13H4zM8.5 8a3.5 3.5 0 017 0' },
];

export const abaDoCaminho = (pathname) => {
  const resto = (pathname || '').replace(/\/+$/, '') || '/';
  return ABAS.find(a => loja(a.caminho) === resto)?.id || null;
};

export default function Abas({ atual, quantidade }) {
  const navigate = useNavigate();
  return (
    <nav className="loja-abas" aria-label="Principal" data-testid="abas">
      {ABAS.map(a => (
        <button key={a.id} type="button" onClick={() => navigate(loja(a.caminho))} data-testid={`aba-${a.id}`}
          aria-current={atual === a.id ? 'page' : undefined}
          aria-label={a.id === 'sacola' && quantidade ? `Sacola, ${quantidade} ${quantidade === 1 ? 'item' : 'itens'}` : undefined}>
          <span className="loja-aba-icone">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1"
              strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={a.d} /></svg>
          </span>
          {a.nome}
          {a.id === 'sacola' && quantidade > 0 && (
            <span key={quantidade} className="loja-aba-conta" data-testid="aba-conta">{quantidade}</span>
          )}
        </button>
      ))}
    </nav>
  );
}
