// Texto e link do botão "Avisar no WhatsApp do EMAÚS" (página /reservar).
// O número vem das configurações públicas (GET /api/public/reservas/config).

const WEEKDAYS = ['domingo', 'segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado'];

/** "sexta, 12/12" a partir de "2026-12-12" (a data é a NOITE escolhida). */
export function nightLabel(iso) {
  const [y, m, d] = iso.split('-').map(Number);
  const dt = new Date(y, m - 1, d);
  return `${WEEKDAYS[dt.getDay()]}, ${String(d).padStart(2, '0')}/${String(m).padStart(2, '0')}`;
}

export function whatsappMessage({ name, date, time, people, areaLabel }) {
  const pessoas = `${people} ${Number(people) === 1 ? 'pessoa' : 'pessoas'}`;
  return `Paz! Acabei de realizar uma reserva.\n${name}, ${nightLabel(date)} às ${time}, ${pessoas}, ${areaLabel}.`;
}

/** Link wa.me, ou null quando a loja não tem número salvo. */
export function whatsappLink(storeNumber, reservation) {
  const digits = String(storeNumber || '').replace(/\D/g, '');
  if (digits.length < 10) return null;
  return `https://wa.me/${digits}?text=${encodeURIComponent(whatsappMessage(reservation))}`;
}

export function phoneDigits(value) {
  return String(value || '').replace(/\D/g, '');
}

export function isValidPhone(value) {
  const n = phoneDigits(value).length;
  return n >= 10 && n <= 13;
}
