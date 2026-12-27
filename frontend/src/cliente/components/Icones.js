// Ícones pequenos usados em mais de uma tela.
import React from 'react';

const base = { viewBox: '0 0 24 24', 'aria-hidden': 'true' };
const traco = { ...base, fill: 'none', stroke: 'currentColor', strokeLinecap: 'round', strokeLinejoin: 'round' };

export const Certo = ({ t = 16 }) => <svg width={t} height={t} {...traco} strokeWidth="3"><path d="M5 13l4 4L19 7" /></svg>;
export const Estrela = ({ t = 24 }) => (
  <svg width={t} height={t} {...base} fill="#FFB27A"><path d="M12 2.5l2.9 6 6.6.9-4.8 4.6 1.2 6.6L12 17.4l-5.9 3.2 1.2-6.6L2.5 9.4l6.6-.9z" /></svg>
);
export const Bilhete = ({ t = 24 }) => (
  <svg width={t} height={t} {...traco} strokeWidth="2"><path d="M3 6h18v4a2 2 0 000 4v4H3v-4a2 2 0 000-4zM14 6v12" /></svg>
);
