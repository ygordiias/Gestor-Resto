// Último endereço, do aparelho (dadosCliente.js) ou da conta de pontos (/public/pontos/eu), nos campos da sacola.
import { separarNumero } from './viaCep';

// Dados guardados antes do campo Número têm "Rua das Flores, 120" junto: separa. Sem endereço: null.
export function enderecoSalvo(dados) {
  if (!dados?.address) return null;
  const { rua, numero } = dados.number ? { rua: dados.address, numero: dados.number } : separarNumero(dados.address);
  return { address: rua, number: numero, cep: dados.cep || '', complement: dados.complement || '', delivery_zone_id: dados.delivery_zone_id || '' };
}

// O pedido guarda uma linha só: "Rua das Flores, 120 — apto 2".
export function enderecoDaConta(ultimo) {
  const [address, ...complemento] = String(ultimo?.address || '').split(' — ');
  return enderecoSalvo({ address, complement: complemento.join(' — '), delivery_zone_id: ultimo?.delivery_zone_id });
}
