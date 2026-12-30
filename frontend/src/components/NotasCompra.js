// Financeiro › Notas: lê a nota pela câmera, completa os dados e grava como despesa paga ou a vencer.
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { AlertTriangle, Camera, CheckCircle2, Keyboard, Loader2, PencilLine, ScanLine, Trash2, X } from 'lucide-react';
import NotaScanner from './NotaScanner';
import { FalarItens, LinhasEntrada, linhasProntas, novoPedido } from './EntradaEstoque';
import { Card, CardContent, CardHeader, CardTitle } from './ui/card';
import { Input } from './ui/input';
import { Button } from './ui/button';
import api, { financeAPI, stockAPI } from '../lib/api';
import { formatCurrency } from '../lib/utils';
import { prepararFoto } from '../lib/fotoProduto';
import { TIPOS, arquivoDaFoto, chaveDaNota, lerValor, pareceNota, valorNoCampo } from '../lib/notaCompra';

const PAGAMENTOS = [['pix', 'Pix'], ['dinheiro', 'Dinheiro'], ['cartao', 'Cartão'], ['boleto', 'Boleto'],
  ['transferencia', 'Transferência']];
const NOME_TIPO = Object.fromEntries(TIPOS);
const selectClass = 'flex h-11 w-full rounded-md border border-input bg-background px-3 py-2 text-sm';

const hoje = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/Sao_Paulo' });
const brDate = (iso) => (iso ? iso.split('-').reverse().join('/') : '');
const vazia = () => ({ tipo: '', descricao: '', valor: '', data: hoje(), fornecedor: '', pagamento: 'pix', pago: true, vencimento: '' });
const erroDaApi = (err, padrao) => {
  const d = err?.response?.data?.detail;
  if (typeof d === 'string') return d;
  return err?.response ? padrao : 'Sem conexão com o servidor. Os dados continuam na tela: tente de novo.';
};

function Aviso({ children, testid }) {
  return (
    <div role="alert" data-testid={testid} className="flex items-start gap-2 rounded-md border-2 border-foreground p-3 text-sm font-medium">
      <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" /><div>{children}</div>
    </div>
  );
}

function Lancamento({ onSaved }) {
  const [passo, setPasso] = useState('inicio'); // inicio | camera | chave | dados
  const [f, setF] = useState(vazia);
  const [nota, setNota] = useState(null); // resposta da leitura
  const [buscando, setBuscando] = useState(false);
  const [aviso, setAviso] = useState('');
  const [chave, setChave] = useState('');
  const [foto, setFoto] = useState(null);
  const [salvando, setSalvando] = useState(false);
  const [entrada, setEntrada] = useState({ linhas: [], itens: [] }); // o que entra no estoque
  const mexidos = useRef(new Set()); // campos que a pessoa já preencheu: a consulta não troca
  const leitura = useRef(0);

  const set = (k, v) => { mexidos.current.add(k); setF((x) => ({ ...x, [k]: v })); };
  const recomecar = (novoPasso = 'inicio') => {
    leitura.current += 1;
    mexidos.current = new Set();
    setF(vazia()); setNota(null); setAviso(''); setChave(''); setFoto(null); setBuscando(false); setPasso(novoPasso);
    setEntrada({ linhas: [], itens: [] });
  };

  // O formulário abre na hora; o que a consulta trouxer entra depois, sem apagar o que foi digitado.
  const buscar = async (codigo) => {
    const minha = ++leitura.current;
    setAviso(''); setBuscando(true); setPasso('dados');
    try {
      const { data } = await financeAPI.scanPurchase(codigo);
      if (minha !== leitura.current) return;
      setNota(data);
      const novo = { valor: valorNoCampo(data.valor), data: data.data, fornecedor: data.fornecedor, tipo: data.tipo_sugerido };
      setF((x) => {
        const y = { ...x };
        Object.entries(novo).forEach(([k, v]) => { if (v && !mexidos.current.has(k)) y[k] = v; });
        return y;
      });
      if (data.itens?.length && !data.ja_lancada) {
        stockAPI.interpretar({ itens: data.itens.filter((i) => i.quantidade > 0).map(({ nome, quantidade, unidade, valor_total }) => ({ nome, quantidade, unidade, valor_total })) })
          .then(({ data: d }) => { if (minha === leitura.current) setEntrada((x) => ({ itens: d.itens, linhas: [...x.linhas, ...d.linhas] })); })
          .catch(() => {}); // sem sugestão, a nota é lançada do mesmo jeito
      }
      if (!data.ja_lancada && !data.valor) setAviso('A nota foi lida, mas a SEFAZ não informou o valor agora. Digite o valor da nota.');
    } catch (err) {
      if (minha !== leitura.current) return;
      if (err?.response?.status === 422) {
        setPasso('inicio');
        setAviso(erroDaApi(err, 'Não deu para ler essa nota.'));
      } else {
        // Sem consulta, a chave ainda vai junto: o servidor confere na gravação.
        setNota({ chave: chaveDaNota(codigo), itens: [] });
        setAviso('Não deu para consultar a nota agora. Preencha o valor e salve assim mesmo.');
      }
    } finally {
      if (minha === leitura.current) setBuscando(false);
    }
  };

  const aoLer = (texto) => {
    if (!pareceNota(texto)) return false;
    try { navigator.vibrate?.(120); } catch { /* sem vibração */ }
    buscar(texto);
    return true;
  };

  const salvar = async (e) => {
    e.preventDefault();
    const valor = lerValor(f.valor);
    if (!f.tipo) { toast.error('Escolha a categoria'); return; }
    if (f.descricao.trim().length < 2) { toast.error('Escreva do que é esse gasto'); return; }
    if (!(valor > 0)) { toast.error('Informe o valor da nota'); return; }
    if (!f.pago && !f.vencimento) { toast.error('Informe quando vence'); return; }
    const paraEstoque = linhasProntas(entrada.linhas);
    if (!paraEstoque) { toast.error('No estoque, há item sem quantidade. Preencha ou tire da lista.'); return; }
    setSalvando(true);
    try {
      const { data } = await financeAPI.createPurchase({
        tipo: f.tipo, descricao: f.descricao.trim(), valor, data_compra: f.data, fornecedor: f.fornecedor.trim() || null,
        chave: nota?.chave || null, itens: nota?.itens || [], pago: f.pago,
        data_vencimento: f.pago ? null : f.vencimento, forma_pagamento: f.pagamento,
      });
      if (foto) {
        try {
          await financeAPI.uploadReceipt(data.id, foto);
        } catch {
          toast.error('Nota lançada, mas a foto não foi enviada. Anexe de novo em A vencer › Pagas.');
        }
      }
      if (paraEstoque.length) {
        try {
          await stockAPI.darEntrada({ request_id: novoPedido(), origem: 'nota', despesa_id: data.id, linhas: paraEstoque });
        } catch {
          toast.error('Nota lançada, mas o estoque não foi atualizado. Dê a entrada em Estoque.', { duration: 10000 });
        }
      }
      toast.success(`${NOME_TIPO[f.tipo]}: ${formatCurrency(valor)} lançado`);
      recomecar();
      onSaved?.();
    } catch (err) {
      toast.error(erroDaApi(err, 'Não deu para salvar a nota'));
    } finally {
      setSalvando(false);
    }
  };

  const escolherFoto = async (e) => {
    const arquivo = e.target.files?.[0];
    e.target.value = '';
    if (!arquivo) return;
    try {
      setFoto(arquivoDaFoto(await prepararFoto(arquivo)));
    } catch (err) {
      toast.error(err.message);
    }
  };

  if (passo === 'camera') {
    return (
      <Card><CardContent className="space-y-3 pt-6">
        <NotaScanner onTexto={aoLer} onFalha={(tipo) => {
          setPasso('inicio');
          setAviso(tipo === 'negada'
            ? 'A câmera está bloqueada. Libere a câmera para este site nas configurações do navegador, ou digite a chave.'
            : 'Não deu para abrir a câmera neste aparelho. Digite a chave ou lance sem escanear.');
        }} />
        <div className="grid grid-cols-2 gap-2">
          <Button type="button" variant="outline" className="h-12" onClick={() => setPasso('chave')}>Digitar a chave</Button>
          <Button type="button" variant="outline" className="h-12" onClick={() => recomecar()}>Cancelar</Button>
        </div>
      </CardContent></Card>
    );
  }

  if (passo === 'inicio' || passo === 'chave') {
    return (
      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-lg">Lançar nota de compra</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          {aviso && <Aviso>{aviso}</Aviso>}
          <Button type="button" className="h-16 w-full text-lg" onClick={() => { setAviso(''); setPasso('camera'); }} data-testid="nota-escanear">
            <ScanLine className="mr-2 h-6 w-6" />Escanear nota
          </Button>
          {passo === 'chave' ? (
            <form className="space-y-2" onSubmit={(e) => {
              e.preventDefault();
              if (chaveDaNota(chave)) buscar(chaveDaNota(chave));
              else toast.error('A chave tem 44 números. Confira.');
            }}>
              <label className="block text-sm font-medium" htmlFor="nota-chave">Chave de acesso (44 números da nota)</label>
              <Input id="nota-chave" inputMode="numeric" autoComplete="off" value={chave} onChange={(e) => setChave(e.target.value)} className="h-11" />
              <Button type="submit" className="h-11 w-full">Buscar nota</Button>
            </form>
          ) : (
            <div className="grid gap-2 sm:grid-cols-2">
              <Button type="button" variant="outline" className="h-12" onClick={() => setPasso('chave')}>
                <Keyboard className="mr-2 h-4 w-4" />Digitar a chave
              </Button>
              <Button type="button" variant="outline" className="h-12" onClick={() => recomecar('dados')} data-testid="nota-manual">
                <PencilLine className="mr-2 h-4 w-4" />Lançar sem escanear
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    );
  }

  if (nota?.ja_lancada) {
    const j = nota.ja_lancada;
    return (
      <Card><CardContent className="space-y-3 pt-6">
        <Aviso testid="nota-repetida">
          Essa nota já foi lançada: {j.descricao}, {formatCurrency(j.valor)}, em {brDate(j.data)}{j.por ? `, por ${j.por}` : ''}. Nada foi gravado de novo.
        </Aviso>
        <Button type="button" className="h-12 w-full" onClick={() => recomecar('camera')}>Escanear outra</Button>
        <Button type="button" variant="outline" className="h-12 w-full" onClick={() => recomecar()}>Voltar</Button>
      </CardContent></Card>
    );
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between pb-2">
        <CardTitle className="text-lg">Dados da compra</CardTitle>
        <Button type="button" variant="ghost" size="sm" onClick={() => recomecar()}><X className="mr-1 h-4 w-4" />Cancelar</Button>
      </CardHeader>
      <CardContent>
        <form onSubmit={salvar} className="space-y-4">
          {buscando && (
            <p role="status" className="flex items-center gap-2 rounded-md border p-3 text-sm font-medium">
              <Loader2 className="h-4 w-4 animate-spin" />Nota lida. Buscando valor e itens; pode ir preenchendo.
            </p>
          )}
          {!buscando && nota?.consultada && (
            <p role="status" className="flex items-center gap-2 rounded-md border p-3 text-sm font-medium" data-testid="nota-ok">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              Nota {nota.numero_nota} preenchida{nota.itens.length ? `, com ${nota.itens.length} ${nota.itens.length === 1 ? 'item' : 'itens'}` : ''}. Confira o valor.
            </p>
          )}
          {aviso && <Aviso>{aviso}</Aviso>}
          <label className="block text-sm font-medium">
            Valor (R$)
            <Input inputMode="decimal" value={f.valor} onChange={(e) => set('valor', e.target.value)} placeholder="0,00"
              className="mt-1 h-14 text-2xl font-bold" data-testid="nota-valor" />
          </label>
          <fieldset>
            <legend className="mb-1 text-sm font-medium">Categoria</legend>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {TIPOS.map(([v, nome]) => (
                <Button key={v} type="button" variant={f.tipo === v ? 'default' : 'outline'} aria-pressed={f.tipo === v}
                  className="h-12 whitespace-normal px-2 leading-tight" onClick={() => set('tipo', v)} data-testid={`nota-tipo-${v}`}>
                  {f.tipo === v && <CheckCircle2 className="mr-1 h-4 w-4 shrink-0" />}{nome}
                </Button>
              ))}
            </div>
          </fieldset>
          <label className="block text-sm font-medium">
            Do que é esse gasto?
            <Input value={f.descricao} maxLength={200} onChange={(e) => set('descricao', e.target.value)}
              placeholder="Ex.: carne para o fim de semana" className="mt-1 h-11" data-testid="nota-descricao" />
          </label>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-sm font-medium">
              Loja ou fornecedor
              <Input value={f.fornecedor} maxLength={120} onChange={(e) => set('fornecedor', e.target.value)} className="mt-1 h-11" />
            </label>
            <label className="block text-sm font-medium">
              Data da compra
              <Input type="date" max={hoje()} required value={f.data} onChange={(e) => set('data', e.target.value)} className="mt-1 h-11" />
            </label>
            <label className="block text-sm font-medium">
              Situação
              <select className={`${selectClass} mt-1`} value={f.pago ? 'pago' : 'vencer'} onChange={(e) => set('pago', e.target.value === 'pago')}>
                <option value="pago">Já paguei</option>
                <option value="vencer">Vou pagar depois</option>
              </select>
            </label>
            <label className="block text-sm font-medium">
              Forma de pagamento
              <select className={`${selectClass} mt-1`} value={f.pagamento} onChange={(e) => set('pagamento', e.target.value)}>
                {PAGAMENTOS.map(([v, nome]) => <option key={v} value={v}>{nome}</option>)}
              </select>
            </label>
            {!f.pago && (
              <label className="block text-sm font-medium">
                Vence em
                <Input type="date" value={f.vencimento} onChange={(e) => set('vencimento', e.target.value)} className="mt-1 h-11" />
              </label>
            )}
          </div>
          <fieldset className="space-y-3 rounded-md border p-3">
            <legend className="px-1 text-sm font-medium">Entrada no estoque (opcional)</legend>
            <LinhasEntrada {...entrada} onChange={(linhas) => setEntrada((x) => ({ ...x, linhas }))} />
            <FalarItens onLinhas={(d) => setEntrada((x) => ({ itens: d.itens, linhas: [...x.linhas, ...d.linhas] }))} />
          </fieldset>
          <label className="flex min-h-[44px] cursor-pointer items-center gap-2 text-sm">
            <Camera className="h-4 w-4 shrink-0" />
            <span className="underline">{foto ? 'Foto pronta para enviar (tocar para trocar)' : 'Guardar uma foto da nota (opcional)'}</span>
            <input type="file" accept="image/*" capture="environment" className="hidden" onChange={escolherFoto} />
          </label>
          <Button type="submit" disabled={salvando} className="h-14 w-full text-lg" data-testid="nota-salvar">
            {salvando ? <Loader2 className="h-5 w-5 animate-spin" /> : 'Salvar nota'}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function ComprasDoMes({ versao, onChanged }) {
  const [mes, setMes] = useState(hoje().slice(0, 7));
  const [dados, setDados] = useState(null);
  const [erro, setErro] = useState('');
  const [aberta, setAberta] = useState(null);
  const [limite, setLimite] = useState(30);

  const carregar = useCallback(() => {
    if (!mes) return undefined;
    let vivo = true;
    setErro('');
    financeAPI.listPurchases({ mes, limit: limite })
      .then(({ data }) => { if (vivo) setDados(data); })
      .catch((err) => { if (vivo) { setDados(null); setErro(erroDaApi(err, 'Não deu para carregar as notas')); } });
    return () => { vivo = false; };
  }, [mes, limite]);
  useEffect(carregar, [carregar, versao]);

  const excluir = async (n) => {
    const motivo = window.prompt(`Excluir "${n.descricao}" (${formatCurrency(n.valor)})? Escreva o motivo (mínimo 4 letras).`);
    if (motivo === null) return;
    if (motivo.trim().length < 4) { toast.error('Escreva o motivo (mínimo 4 letras)'); return; }
    try {
      // Regra do Financeiro: lançamento pago é reaberto antes de ser cancelado.
      if (n.status === 'paga') await financeAPI.reopenExpense(n.id, motivo.trim());
      await financeAPI.cancelExpense(n.id, motivo.trim());
      const { data } = await stockAPI.entradas({ despesa_id: n.id });
      const feitas = data.filter((e) => !e.desfeita);
      for (const e of feitas) await stockAPI.desfazerEntrada(e.id);
      toast.success(`Nota excluída${feitas.length ? ' e entrada no estoque desfeita' : ''}. Ela pode ser lançada de novo.`);
    } catch (err) {
      toast.error(erroDaApi(err, 'Não deu para excluir'));
    }
    onChanged();
  };
  const abrirFoto = async (n, c) => {
    try {
      const res = await api.get(financeAPI.receiptUrl(n.id, c.id), { responseType: 'blob' });
      window.open(URL.createObjectURL(res.data), '_blank', 'noopener');
    } catch {
      toast.error('Não foi possível abrir a foto');
    }
  };

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-2">
        <CardTitle className="text-lg">Compras do mês</CardTitle>
        <Input type="month" aria-label="Mês" value={mes} onChange={(e) => setMes(e.target.value)} className="h-10 w-44" />
      </CardHeader>
      <CardContent className="space-y-4">
        {erro && <Aviso>{erro}</Aviso>}
        {!dados && !erro && <Loader2 className="h-5 w-5 animate-spin" />}
        {dados && dados.total === 0 && <p className="text-sm text-muted-foreground">Nenhuma nota lançada neste mês.</p>}
        {dados && dados.total > 0 && (
          <>
            <p className="text-2xl font-bold">{formatCurrency(dados.valor_total)}
              <span className="ml-2 text-sm font-normal text-muted-foreground">em {dados.total} {dados.total === 1 ? 'nota' : 'notas'}</span>
            </p>
            <ul className="space-y-2">
              {dados.por_tipo.map((t) => (
                <li key={t.tipo} className="text-sm">
                  <div className="flex justify-between"><span>{t.nome}</span><span className="font-semibold">{formatCurrency(t.total)}</span></div>
                  <div className="mt-1 h-2 rounded bg-muted">
                    <div className="h-2 rounded bg-foreground" style={{ width: `${Math.max(2, (t.total / dados.valor_total) * 100)}%` }} />
                  </div>
                </li>
              ))}
            </ul>
            <ul className="divide-y border-t">
              {dados.items.map((n) => (
                <li key={n.id} className="py-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="font-medium">{n.descricao}</div>
                      <div className="text-xs text-muted-foreground">
                        {brDate(n.data_competencia)} · {NOME_TIPO[n.categoria_compra] || 'Outros'}{n.fornecedor ? ` · ${n.fornecedor}` : ''}
                        {n.status === 'paga' ? ' · paga' : ` · vence ${brDate(n.data_vencimento)}`}
                      </div>
                    </div>
                    <div className="shrink-0 font-semibold">{formatCurrency(n.valor)}</div>
                  </div>
                  <div className="flex flex-wrap items-center gap-x-4 text-sm">
                    {n.itens.length > 0 && (
                      <button type="button" className="min-h-[40px] underline" aria-expanded={aberta === n.id}
                        onClick={() => setAberta(aberta === n.id ? null : n.id)}>
                        {aberta === n.id ? 'Fechar itens' : `Ver itens (${n.itens.length})`}
                      </button>
                    )}
                    {n.comprovantes.map((c) => (
                      <button key={c.id} type="button" className="min-h-[40px] underline" onClick={() => abrirFoto(n, c)}>Ver foto</button>
                    ))}
                    <button type="button" className="inline-flex min-h-[40px] items-center gap-1 underline" onClick={() => excluir(n)}>
                      <Trash2 className="h-4 w-4" />Excluir
                    </button>
                  </div>
                  {aberta === n.id && (
                    <ul className="space-y-1 rounded-md border p-3 text-sm">
                      {n.itens.map((i, k) => (
                        <li key={k} className="flex justify-between gap-3">
                          <span>{i.nome} <span className="text-muted-foreground">{i.quantidade.toLocaleString('pt-BR')} {i.unidade}</span></span>
                          <span className="shrink-0">{formatCurrency(i.valor_total)}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
            {dados.total > dados.items.length && limite < 200 && (
              <Button type="button" variant="outline" className="h-11 w-full" onClick={() => setLimite(200)}>Mostrar mais notas</Button>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

export default function NotasCompra({ onSaved }) {
  const [versao, setVersao] = useState(0);
  const mudou = () => { setVersao((v) => v + 1); onSaved?.(); };
  return (
    <div className="space-y-4">
      <Lancamento onSaved={mudou} />
      <ComprasDoMes versao={versao} onChanged={mudou} />
    </div>
  );
}
