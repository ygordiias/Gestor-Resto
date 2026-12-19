// Horário de funcionamento: dias da semana (1 = segunda ... 7 = domingo) e
// conversões usadas pelo painel de Configurações e pelas Reservas.
export const WEEKDAYS = [
  ['1', 'Segunda'], ['2', 'Terça'], ['3', 'Quarta'], ['4', 'Quinta'],
  ['5', 'Sexta'], ['6', 'Sábado'], ['7', 'Domingo'],
];

// Texto de um dia: "19:00 às 01:00" ou "Fechado".
export const dayText = (h) => (h ? `${h.open} às ${h.close}` : 'Fechado');

// "2026-12-24, 2026-12-31" -> ["2026-12-24", "2026-12-31"]
export const parseClosedDates = (text) => (text || '')
  .split(/[,\s]+/).map((s) => s.trim()).filter(Boolean);
