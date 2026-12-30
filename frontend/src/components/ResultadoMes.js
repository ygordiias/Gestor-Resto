// Financeiro › Lucro: responde se o mês está dando lucro, comparando CMV e compras.
import React, { useEffect, useState } from 'react';
import { AlertTriangle, HelpCircle, Loader2, TrendingDown, TrendingUp } from 'lucide-react';
import { Card, CardContent, CardHeader, CardTitle } from './ui/card';
import { Input } from './ui/input';
import { financeAPI } from '../lib/api';
import { formatCurrency } from '../lib/utils';

const hoje = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/Sao_Paulo' });
const brDate = (iso) => iso.split('-').reverse().join('/');
const pct = (v) => (v === null || v === undefined ? '' : `${v.toLocaleString('pt-BR')}%`);
const NOME_CONTA = {
  energia: 'Energia', agua: 'Água', gas: 'Gás', aluguel: 'Aluguel', internet: 'Internet', folha: 'Folha',
  extras_freelancer: 'Extras/freelancer', impostos: 'Impostos', manutencao: 'Manutenção', outros: 'Outros',
};

// Cada situação tem ícone e texto próprios: ninguém precisa distinguir pela cor.
const SITUACAO = {
  lucro: [TrendingUp, 'Sim, está dando lucro'],
  prejuizo: [TrendingDown, 'Não, está dando prejuízo'],
  atencao: [AlertTriangle, 'No limite: uma conta dá lucro e a outra não'],
  sem_dados: [HelpCircle, 'Ainda faltam dados para responder'],
};

export function fraseDoResultado(r) {
  const valores = [r.lucro_cmv, r.lucro_compras].filter((v) => v !== null && v !== undefined);
  if (r.situacao === 'sem_dados' || !valores.length) return 'Lance as notas de compra e complete as fichas técnicas.';
  const [menor, maior] = [Math.min(...valores), Math.max(...valores)];
  if (r.situacao === 'atencao') return `O resultado fica entre ${formatCurrency(menor)} e ${formatCurrency(maior)}.`;
  const nome = r.situacao === 'lucro' ? 'Lucro' : 'Prejuízo';
  const [a, b] = [Math.abs(menor), Math.abs(maior)].sort((x, y) => x - y);
  return a === b ? `${nome} de ${formatCurrency(a)}.` : `${nome} entre ${formatCurrency(a)} e ${formatCurrency(b)}.`;
}

function Coluna({ titulo, explica, comida, nomeComida, percentual, r, lucro, margem, falta }) {
  const linha = (nome, valor) => (
    <div className="flex justify-between gap-3 py-1"><dt>{nome}</dt><dd className="shrink-0">{valor}</dd></div>
  );
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base">{titulo}</CardTitle>
        <p className="text-sm text-muted-foreground">{explica}</p>
      </CardHeader>
      <CardContent>
        {lucro === null ? <p className="text-sm font-medium">{falta}</p> : (
          <dl className="text-sm">
            {linha('Vendas de produtos', formatCurrency(r.receita))}
            {linha(`${nomeComida} (${pct(percentual)} da venda)`, `− ${formatCurrency(comida)}`)}
            {linha('Taxa das plataformas', `− ${formatCurrency(r.taxa_plataforma)}`)}
            {linha('Contas da casa', `− ${formatCurrency(r.contas)}`)}
            <div className="mt-1 flex justify-between gap-3 border-t-2 border-foreground pt-2 text-base font-bold">
              <dt>{lucro > 0 ? 'Lucro' : 'Prejuízo'} ({pct(margem)})</dt><dd>{formatCurrency(lucro)}</dd>
            </div>
          </dl>
        )}
      </CardContent>
    </Card>
  );
}

export default function ResultadoMes({ refreshKey }) {
  const [mes, setMes] = useState(hoje().slice(0, 7));
  const [r, setR] = useState(null);
  const [erro, setErro] = useState('');

  useEffect(() => {
    if (!mes) return undefined;
    let vivo = true;
    setR(null);
    setErro('');
    financeAPI.report('result', { mes })
      .then(({ data }) => { if (vivo) setR(data); })
      .catch((err) => {
        const d = err?.response?.data?.detail;
        if (vivo) setErro(typeof d === 'string' ? d : 'Não deu para calcular agora. Tente de novo.');
      });
    return () => { vivo = false; };
  }, [mes, refreshKey]);

  const [Icone, titulo] = SITUACAO[r?.situacao] || SITUACAO.sem_dados;
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-2">
          <CardTitle className="text-lg">Estamos tendo lucro?</CardTitle>
          <Input type="month" aria-label="Mês" max={hoje().slice(0, 7)} value={mes} onChange={(e) => setMes(e.target.value)} className="h-10 w-44" />
        </CardHeader>
        <CardContent>
          {erro && <p role="alert" className="text-sm font-medium">{erro}</p>}
          {!r && !erro && <Loader2 className="h-5 w-5 animate-spin" />}
          {r && (
            <div className="flex items-start gap-3" data-testid="resultado">
              <Icone className="mt-1 h-9 w-9 shrink-0" />
              <div>
                <p className="text-2xl font-bold">{titulo}</p>
                <p className="text-lg">{fraseDoResultado(r)}</p>
                <p className="text-sm text-muted-foreground">
                  De {brDate(r.inicio)} a {brDate(r.fim)}.{!r.mes_fechado && ' Mês em andamento: as contas da casa entram na proporção dos dias.'}
                </p>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
      {r && (
        <>
          <div className="grid gap-4 md:grid-cols-2">
            <Coluna titulo="Pelo CMV" explica="O custo do que foi vendido, pela ficha técnica." nomeComida="CMV"
              comida={r.cmv_estimado} percentual={r.cmv_pct} lucro={r.lucro_cmv} margem={r.margem_cmv_pct} r={r}
              falta={`Só ${pct(r.cobertura_fichas_pct)} da venda tem custo na ficha técnica. Precisa de pelo menos 50%.`} />
            <Coluna titulo="Pelas compras" explica="O que foi gasto de verdade com insumos." nomeComida="Compras"
              comida={r.compras} percentual={r.compras_pct} lucro={r.lucro_compras} margem={r.margem_compras_pct} r={r}
              falta="Faltam notas de compra neste mês para fazer esta conta." />
          </div>
          {r.diferenca_compras_cmv !== null && r.lucro_compras !== null && (
            <Card><CardContent className="pt-6 text-sm">
              {r.diferenca_compras_cmv > 0
                ? <><b>Comprou {formatCurrency(r.diferenca_compras_cmv)} a mais do que o CMV.</b> Pode ser estoque que sobrou, desperdício, ou ficha com quantidade ou preço desatualizado.</>
                : <><b>Comprou {formatCurrency(-r.diferenca_compras_cmv)} a menos do que o CMV.</b> Pode ser estoque de antes sendo usado, ou nota que faltou lançar.</>}
            </CardContent></Card>
          )}
          {r.avisos.length > 0 && (
            <Card>
              <CardHeader className="pb-2"><CardTitle className="text-base">Para a conta ficar mais certa</CardTitle></CardHeader>
              <CardContent className="space-y-2 text-sm">
                {r.avisos.map((a) => <p key={a} className="flex items-start gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{a}</p>)}
                {r.produtos_sem_custo.length > 0 && (
                  <details><summary className="min-h-[40px] cursor-pointer underline">Ver produtos sem custo</summary>{r.produtos_sem_custo.join(', ')}</details>
                )}
              </CardContent>
            </Card>
          )}
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-base">Contas da casa no mês: {formatCurrency(r.contas_mes)}</CardTitle></CardHeader>
            <CardContent className="space-y-1 text-sm">
              {r.contas_por_categoria.map((c) => (
                <div key={c.categoria} className="flex justify-between"><span>{NOME_CONTA[c.categoria] || c.categoria}</span><span>{formatCurrency(c.total)}</span></div>
              ))}
              <p className="pt-2 text-muted-foreground">
                Fora da conta: {formatCurrency(r.fora_da_conta.taxa_servico)} dos 10% (é da equipe) e {formatCurrency(r.fora_da_conta.taxa_entrega)} de taxa de entrega.
              </p>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
