// Estoque › O que cada venda baixa: mostra o que sai do estoque em cada item vendido (salão e delivery)
// e deixa definir na mão. Ex.: Combo Amós = 1 carne + 1 pão + 1 refri.
import React, { useCallback, useEffect, useState } from 'react';
import { toast } from 'sonner';
import { AlertTriangle, CheckCircle2, Loader2, Plus, X } from 'lucide-react';
import { Card, CardContent, CardHeader, CardTitle } from './ui/card';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { stockAPI } from '../lib/api';
import { lerValor } from '../lib/notaCompra';

const selectClass = 'flex h-11 w-full rounded-md border border-input bg-background px-3 py-2 text-sm';
const erroDaApi = (err, padrao) => (typeof err?.response?.data?.detail === 'string' ? err.response.data.detail : padrao);
const num = (v) => Number(v).toLocaleString('pt-BR', { maximumFractionDigits: 3 });

function Editor({ linha, itens, onSalvo, onFechar }) {
  const inicio = linha.definido ? linha.partes.map((p) => ({ id: p.stock_item_id, q: String(p.quantidade).replace('.', ',') })) : [];
  const [partes, setPartes] = useState(inicio.length ? inicio : [{ id: '', q: '1' }]);
  const [refri, setRefri] = useState(linha.refri);
  const [salvando, setSalvando] = useState(false);
  const mudar = (i, x) => setPartes(partes.map((p, k) => (k === i ? { ...p, ...x } : p)));

  const salvar = async () => {
    const boas = partes.filter((p) => p.id);
    if (boas.some((p) => !(lerValor(p.q) > 0))) { toast.error('Preencha a quantidade'); return; }
    if (new Set(boas.map((p) => p.id)).size !== boas.length) { toast.error('O mesmo item está duas vezes'); return; }
    setSalvando(true);
    try {
      await stockAPI.salvarConsumo({ nome: linha.nome, refri, partes: boas.map((p) => ({ stock_item_id: p.id, quantidade: lerValor(p.q) })) });
      toast.success('Salvo. Vale para as próximas vendas.');
      onSalvo();
    } catch (err) {
      toast.error(erroDaApi(err, 'Não deu para salvar'));
      setSalvando(false);
    }
  };

  return (
    <div className="mt-2 space-y-2 rounded-md border p-3">
      <p className="text-sm font-medium">Cada unidade vendida tira do estoque:</p>
      {partes.map((p, i) => (
        <div key={i} className="grid grid-cols-[1fr_6rem_2.75rem] gap-2">
          <select className={selectClass} aria-label="Item do estoque" value={p.id} onChange={(e) => mudar(i, { id: e.target.value })}>
            <option value="">Escolha o item</option>
            {itens.map((s) => <option key={s.id} value={s.id}>{s.nome} ({s.unidade})</option>)}
          </select>
          <Input inputMode="decimal" className="h-11" aria-label="Quantidade" value={p.q} onChange={(e) => mudar(i, { q: e.target.value })} />
          <Button type="button" variant="ghost" className="h-11 px-0" aria-label="Tirar item" onClick={() => setPartes(partes.filter((_, k) => k !== i))}><X className="h-4 w-4" /></Button>
        </div>
      ))}
      <Button type="button" variant="outline" className="h-10" onClick={() => setPartes([...partes, { id: '', q: '1' }])}><Plus className="mr-1 h-4 w-4" />Outro item</Button>
      <label className="flex min-h-[44px] items-center gap-2 text-sm">
        <input type="checkbox" className="h-5 w-5" checked={refri} onChange={(e) => setRefri(e.target.checked)} />É combo: sai também 1 refri em lata
      </label>
      <div className="grid grid-cols-2 gap-2">
        <Button type="button" className="h-11" disabled={salvando} onClick={salvar}>{salvando ? <Loader2 className="h-4 w-4 animate-spin" /> : 'Salvar'}</Button>
        <Button type="button" variant="outline" className="h-11" onClick={onFechar}>Cancelar</Button>
      </div>
    </div>
  );
}

export default function BaixaVendas() {
  const [d, setD] = useState(null);
  const [erro, setErro] = useState('');
  const [aberta, setAberta] = useState(null);

  const carregar = useCallback(() => {
    setAberta(null);
    stockAPI.consumo().then(({ data }) => { setD(data); setErro(''); }).catch((err) => setErro(erroDaApi(err, 'Não deu para carregar agora')));
  }, []);
  useEffect(carregar, [carregar]);

  const trocarRefri = async (id) => {
    try {
      await stockAPI.salvarRefriPadrao(id);
      setD((x) => ({ ...x, refri_padrao: id }));
      toast.success('Refri padrão salvo');
    } catch (err) {
      toast.error(erroDaApi(err, 'Não deu para salvar'));
    }
  };

  const parado = (l) => !l.baixa.length && !l.refri && !l.definido;
  const faltam = d ? d.linhas.filter(parado).length : 0;
  return (
    <Card data-testid="baixa-vendas">
      <CardHeader className="pb-2"><CardTitle className="text-lg">O que cada venda baixa</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        {erro && <p role="alert" className="text-sm font-medium">{erro}</p>}
        {!d && !erro && <Loader2 className="h-5 w-5 animate-spin" />}
        {d && (
          <>
            <p className="text-sm">Vendas dos últimos {d.dias} dias, salão e delivery.{' '}
              <b>{faltam ? `${faltam} ainda não ${faltam === 1 ? 'baixa' : 'baixam'} nada.` : 'Todas baixam o estoque.'}</b>
            </p>
            <label className="block text-sm font-medium">
              Refri do combo quando o cliente não escolhe
              <select className={`${selectClass} mt-1`} value={d.refri_padrao || ''} onChange={(e) => trocarRefri(e.target.value)}>
                {!d.refri_padrao && <option value="">Escolha</option>}
                {d.itens.map((s) => <option key={s.id} value={s.id}>{s.nome}</option>)}
              </select>
            </label>
            <ul className="divide-y border-t">
              {d.linhas.map((l) => (
                <li key={l.nome} className="py-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex min-w-0 items-start gap-2">
                      {parado(l) ? <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /> : <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />}
                      <div>
                        <div className="font-medium">{l.nome}</div>
                        <div className="text-sm text-muted-foreground">
                          {num(l.vendidos)} vendidos ·{' '}
                          {[...l.baixa.map((b) => `${num(b.quantidade)} ${b.unidade} ${b.nome}`), ...(l.refri ? ['1 refri'] : [])].join(' + ')
                            || (l.definido ? 'não mexe no estoque' : 'não baixa nada')}
                        </div>
                      </div>
                    </div>
                    {aberta !== l.nome && <Button size="sm" variant="outline" className="h-10 shrink-0" onClick={() => setAberta(l.nome)}>Definir</Button>}
                  </div>
                  {aberta === l.nome && <Editor linha={l} itens={d.itens} onSalvo={carregar} onFechar={() => setAberta(null)} />}
                </li>
              ))}
            </ul>
          </>
        )}
      </CardContent>
    </Card>
  );
}
