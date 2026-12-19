// Situação da loja (aberta/fechada) a partir do que o backend calculou em America/Sao_Paulo.
// O backend manda instantes absolutos (closes_at / next_open com -03:00); comparar instantes
// não depende do fuso do aparelho. Se a página ficou aberta e passou da hora, o selo muda já,
// e o LojaConfigProvider busca a configuração de novo para atualizar o texto.
const instante = (iso) => { const t = Date.parse(iso || ''); return Number.isNaN(t) ? null : t; };

export function situacao(config, agora = Date.now()) {
  const st = config?.store_status;
  if (!st || !st.configured) return null;
  const fecha = instante(st.closes_at);
  const abre = instante(st.next_open);
  if (st.is_open && fecha !== null && agora >= fecha) return { aberto: false, label: 'Fechado agora' };
  if (!st.is_open && abre !== null && agora >= abre) return { aberto: true, label: 'Aberto agora' };
  return { aberto: !!st.is_open, label: st.label || '' };
}

// Quanto falta (ms) para a próxima virada aberto/fechado; null se não houver.
export function proximaVirada(config, agora = Date.now()) {
  const st = config?.store_status;
  const alvo = instante(st?.is_open ? st?.closes_at : st?.next_open);
  return alvo === null ? null : Math.max(0, alvo - agora);
}
