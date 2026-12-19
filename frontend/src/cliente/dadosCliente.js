// Dados do cliente guardados só neste aparelho (localStorage), para o próximo pedido vir preenchido.
// Nada disso vai para o servidor além do próprio pedido. "Esquecer meus dados" apaga tudo.
const CHAVE = 'emaus.cliente.v1';
const CAMPOS = ['customer_name', 'customer_phone', 'address', 'complement', 'delivery_zone_id', 'delivery_type'];
const MAX = 200;

const limpa = (obj) => Object.fromEntries(CAMPOS
  .filter(k => typeof obj?.[k] === 'string')
  .map(k => [k, obj[k].trim().slice(0, MAX)]));

export function lerDados() {
  try {
    const salvo = JSON.parse(window.localStorage.getItem(CHAVE) || 'null');
    const dados = limpa(salvo);
    return dados.customer_name || dados.customer_phone ? dados : null;
  } catch (_) {
    return null; // modo privado, armazenamento cheio ou valor estragado: segue sem dados
  }
}

export function salvarDados(form) {
  try {
    window.localStorage.setItem(CHAVE, JSON.stringify(limpa(form)));
    avisar();
  } catch (_) { /* sem armazenamento: o pedido segue normalmente */ }
}

export function esquecerDados() {
  try { window.localStorage.removeItem(CHAVE); } catch (_) { /* nada a apagar */ }
  avisar();
}

// Outras partes da tela (topo "Olá, Nome") acompanham as mudanças.
const ouvintes = new Set();
function avisar() { ouvintes.forEach(fn => { try { fn(lerDados()); } catch (_) { /* ignora */ } }); }
export function aoMudar(fn) { ouvintes.add(fn); return () => ouvintes.delete(fn); }

// "Olá, Ana" (só o primeiro nome) e "Rua das Flores, 120 · Centro".
export const primeiroNome = (nome) => (nome || '').trim().split(/\s+/)[0] || '';
export function enderecoResumo(dados, zonas) {
  if (!dados || dados.delivery_type === 'retirada') return dados ? 'Retirada no balcão' : '';
  const bairro = (zonas || []).find(z => z.id === dados.delivery_zone_id)?.name;
  return [dados.address, bairro].filter(Boolean).join(' · ');
}
