// Histórico de pedidos: todos os pedidos fechados (site, salão e aplicativos). Só consulta e
// reimpressão: nada aqui muda o pedido. Regras e busca em backend/historico_pedidos.py.
import React, { useEffect, useRef, useState } from 'react';
import { Bike, MapPin, Phone, Printer, Search, ShoppingBag, Utensils } from 'lucide-react';
import Layout from '../components/Layout';
import CustomerPhone from '../components/CustomerPhone';
import ItemOptions from '../components/ItemOptions';
import { itemDisplayName } from '../components/OnlineOrderBadge';
import { Button } from '../components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '../components/ui/dialog';
import { Input } from '../components/ui/input';
import { ordersAPI } from '../lib/api';
import { apiError } from '../lib/billing';
import { dataHora, linkDeLigar, linkDoMapa, nomeDaForma, nomeDoPasso, semProntoDaCozinha, situacao } from '../lib/historicoPedidos';
import { printEtiqueta, printPreBill } from '../lib/impressao';
import { orderIdentity } from '../lib/orderIdentity';
import { formatarTelefone, telefoneValido } from '../lib/telefone';
import { formatCurrency } from '../lib/utils';

const TIPOS = {
  entrega: { nome: 'ENTREGA', Icone: Bike, cor: 'bg-orange-700 text-white' },
  retirada: { nome: 'RETIRADA', Icone: ShoppingBag, cor: 'bg-sky-700 text-white' },
  salao: { nome: 'SALÃO', Icone: Utensils, cor: 'bg-slate-600 text-white' },
};
const FILTROS_TIPO = [['', 'Todos'], ['entrega', 'Entrega'], ['retirada', 'Retirada'], ['salao', 'Salão']];
const ORIGENS = [['', 'Todas as origens'], ['site', 'Site'], ['salao', 'Salão'], ['99', '99'], ['ifood', 'iFood'],
  ['nostfood', 'NostFood'], ['outros', 'Outro']];
const PAUSA_MS = 350;
const SELETOR = 'h-11 rounded-md border border-input bg-background px-3 text-sm text-foreground';

const larguraDaBobina = () => {
  try { return localStorage.getItem('gestorresto_receipt_width') === '58' ? '58' : '80'; } catch { return '80'; }
};

// O código que a equipe fala: EM-0011 no site; "99 #252001" ou "Nº 152" nos outros.
function codigos(o) {
  const id = orderIdentity(o);
  return { grande: id.siteCode || id.primary, menor: [id.siteCode ? id.primary : id.gestor, id.platform || o.delivery_type ? null : id.place].filter(Boolean).join(' · ') };
}

const fone = (v) => (telefoneValido(v) ? formatarTelefone(v) : v);

function Tipo({ kind }) {
  const { nome, Icone, cor } = TIPOS[kind] || TIPOS.salao;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded px-2 py-1 text-sm font-black ${cor}`} data-testid="tipo-pedido">
      <Icone className="h-4 w-4" aria-hidden="true" />{nome}
    </span>
  );
}

function Linha({ o, onAbrir }) {
  const { grande, menor } = codigos(o);
  const aviso = situacao(o);
  return (
    <li>
      <button type="button" onClick={() => onAbrir(o)} data-testid={`historico-${o.id}`}
        className="grid w-full gap-x-4 gap-y-2 rounded-lg border bg-card p-3 text-left hover:border-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary sm:grid-cols-[minmax(9rem,auto)_1fr_auto] sm:items-center">
        <span className="min-w-0">
          <span className="block text-2xl font-black leading-tight">{grande}</span>
          <span className="block text-xs text-muted-foreground">{[menor, o.origin_label].filter(Boolean).join(' · ')}</span>
        </span>
        <span className="min-w-0 space-y-1">
          <span className="flex flex-wrap items-center gap-2">
            <Tipo kind={o.kind} />
            {aviso && <span className="rounded bg-red-700 px-2 py-1 text-xs font-bold text-white">{aviso}</span>}
            {o.neighborhood && <span className="text-sm font-semibold">{o.neighborhood}</span>}
          </span>
          {(o.customer_name || o.customer_phone) && (
            <span className="block break-words text-sm">{[o.customer_name, fone(o.customer_phone)].filter(Boolean).join(' · ')}</span>
          )}
        </span>
        <span className="flex items-baseline justify-between gap-3 sm:block sm:text-right">
          <span className="block text-lg font-bold">{formatCurrency(o.total || 0)}</span>
          <span className="block text-xs text-muted-foreground">
            {dataHora(o.closed_at)}{o.closed_by ? ` · ${o.closed_by}` : ''}
          </span>
        </span>
      </button>
    </li>
  );
}

function Secao({ titulo, children, testId }) {
  return <section className="space-y-1 border-t pt-3 text-sm" data-testid={testId}><h3 className="font-bold">{titulo}</h3>{children}</section>;
}

function Endereco({ address, order }) {
  const mapa = linkDoMapa(address);
  if (!address.street) {
    return <p>{address.removed ? 'Telefone e endereço são apagados 90 dias depois do pedido (LGPD).' : order.address || 'Sem endereço gravado.'}</p>;
  }
  return (
    <>
      <p className="text-lg font-bold" data-testid="endereco-rua">{address.street}</p>
      {address.neighborhood && <p>Bairro: <strong>{address.neighborhood}</strong></p>}
      <p>Complemento e referência: <strong>{address.complement || 'não informado'}</strong></p>
      {(address.city || address.cep) && <p>{[address.city, address.cep && `CEP ${address.cep}`].filter(Boolean).join(' · ')}</p>}
      <Button asChild variant="outline" className="mt-1 min-h-11 w-full">
        <a href={mapa} target="_blank" rel="noopener noreferrer" data-testid="abrir-mapa">
          <MapPin className="mr-2 h-4 w-4" aria-hidden="true" />Abrir no Google Maps
        </a>
      </Button>
    </>
  );
}

function Detalhe({ dados }) {
  const { order, summary, address, payments, steps } = dados;
  const ligar = linkDeLigar(order.customer_phone);
  const fechado = steps[steps.length - 1];
  const textoFechado = `${nomeDoPasso(fechado.step)} em ${dataHora(fechado.at)}${fechado.by ? ` por ${fechado.by}` : ''}`;
  return (
    <div className="space-y-3" data-testid="historico-detalhe">
      <div className="flex flex-wrap items-center gap-2">
        <Tipo kind={summary.kind} />
        <span className="text-sm">{summary.origin_label}</span>
        {situacao(order) && <span className="rounded bg-red-700 px-2 py-1 text-xs font-bold text-white">{situacao(order)}</span>}
      </div>
      {(order.customer_name || order.customer_phone) && (
        <Secao titulo="Cliente" testId="historico-cliente">
          {order.customer_name && <p className="text-lg font-bold">{order.customer_name}</p>}
          <CustomerPhone order={order} />
          {ligar && (
            <Button asChild variant="outline" className="min-h-11 w-full">
              <a href={ligar} data-testid="ligar-cliente"><Phone className="mr-2 h-4 w-4" aria-hidden="true" />Ligar para o cliente</a>
            </Button>
          )}
        </Secao>
      )}
      {summary.kind === 'entrega' && <Secao titulo="Endereço da entrega" testId="historico-endereco"><Endereco address={address} order={order} /></Secao>}
      <Secao titulo="Itens" testId="historico-itens">
        <ul className="space-y-1">
          {(order.items || []).map((i) => (
            <li key={i.id} className={i.status === 'cancelled' ? 'line-through opacity-60' : undefined}>
              <span className="flex justify-between gap-3">
                <span>{i.quantity}x {itemDisplayName(i)}</span><span className="shrink-0">{formatCurrency((i.unit_price || 0) * (i.quantity || 0))}</span>
              </span>
              <ItemOptions item={i} className="text-xs text-muted-foreground" />
              {i.notes && <span className="block text-xs text-muted-foreground">Obs.: {i.notes}</span>}
              {semProntoDaCozinha(order, i) && <span className="block text-xs text-muted-foreground">A cozinha não marcou como pronto</span>}
            </li>
          ))}
        </ul>
        {Number(order.delivery_fee) > 0 && <p className="flex justify-between"><span>Taxa de entrega</span><span>{formatCurrency(order.delivery_fee)}</span></p>}
        {Number(order.service_fee) > 0 && <p className="flex justify-between"><span>Serviço</span><span>{formatCurrency(order.service_fee)}</span></p>}
        <p className="flex justify-between text-lg font-bold"><span>Total</span><span>{formatCurrency(order.total || 0)}</span></p>
      </Secao>
      <Secao titulo="Pagamento" testId="historico-pagamento">
        {payments.length === 0 && (
          <p>{order.settlement_status === 'pending_platform' ? 'Pago pelo aplicativo (repasse)' : 'Nenhum pagamento registrado'}
            {order.payment_method ? ` · ${nomeDaForma(order.payment_method)}` : ''}</p>
        )}
        {payments.map((p, n) => (
          <p key={n} className="flex justify-between gap-3">
            <span>{nomeDaForma(p.method)}{p.by ? ` · recebido por ${p.by}` : ''}</span>
            <strong>{formatCurrency(p.amount || 0)}{p.change > 0 ? ` (troco ${formatCurrency(p.change)})` : ''}</strong>
          </p>
        ))}
      </Secao>
      <Secao titulo="Quem fez" testId="historico-passos">
        {steps.map((p) => (
          <p key={p.step}><strong>{nomeDoPasso(p.step)}</strong>{p.at ? ` · ${dataHora(p.at)}` : ''}{p.by ? ` · ${p.by}` : ''}{p.reason ? ` · ${p.reason}` : ''}</p>
        ))}
        {summary.kind === 'entrega' && !steps.some((p) => p.step === 'out') && <p>Ninguém marcou a saída para entrega.</p>}
      </Secao>
      <div className="grid gap-2 border-t pt-3 sm:grid-cols-2">
        <Button className="min-h-11" onClick={() => printPreBill(order, larguraDaBobina(), { fechado: textoFechado })} data-testid="reimprimir-comanda">
          <Printer className="mr-2 h-4 w-4" aria-hidden="true" />Reimprimir comanda
        </Button>
        {summary.kind !== 'salao' && (
          <Button variant="outline" className="min-h-11" onClick={() => printEtiqueta(order, address, larguraDaBobina())} data-testid="reimprimir-etiqueta">
            <Printer className="mr-2 h-4 w-4" aria-hidden="true" />{summary.kind === 'entrega' ? 'Etiqueta de entrega' : 'Etiqueta de retirada'}
          </Button>
        )}
      </div>
    </div>
  );
}

export default function OrderHistoryPage() {
  const [filtros, setFiltros] = useState({ start: '', end: '', kind: '', origin: '' });
  const [texto, setTexto] = useState('');
  const [busca, setBusca] = useState('');
  const [lista, setLista] = useState(null);
  const [carregando, setCarregando] = useState(true);
  const [erro, setErro] = useState('');
  const [tentativa, setTentativa] = useState(0);
  const [aberto, setAberto] = useState(null); // a linha clicada
  const [detalhe, setDetalhe] = useState(null);
  const [erroDetalhe, setErroDetalhe] = useState('');
  const versao = useRef(0); // resposta atrasada não troca a mais nova

  useEffect(() => {
    const relogio = setTimeout(() => setBusca(texto.trim()), PAUSA_MS);
    return () => clearTimeout(relogio);
  }, [texto]);

  const buscar = async (page) => {
    const minha = ++versao.current;
    setCarregando(true);
    setErro('');
    try {
      const params = Object.fromEntries(Object.entries({ ...filtros, q: busca, page }).filter(([, v]) => v));
      const { data } = await ordersAPI.history(params);
      if (minha !== versao.current) return;
      setLista((antes) => (page > 1 && antes ? { ...data, orders: [...antes.orders, ...data.orders] } : data));
    } catch (e) {
      if (minha !== versao.current) return;
      if (page === 1) setLista(null);
      setErro(apiError(e, 'Não foi possível carregar o histórico'));
    } finally {
      if (minha === versao.current) setCarregando(false);
    }
  };
  useEffect(() => { buscar(1); }, [filtros, busca, tentativa]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { versao.current += 1; }, []);

  useEffect(() => {
    if (!aberto) return undefined;
    let vivo = true;
    setDetalhe(null);
    setErroDetalhe('');
    ordersAPI.historyDetail(aberto.id)
      .then(({ data }) => { if (vivo) setDetalhe(data); })
      .catch((e) => { if (vivo) setErroDetalhe(apiError(e, 'Não foi possível abrir o pedido')); });
    return () => { vivo = false; };
  }, [aberto]);

  const mudar = (campo, valor) => setFiltros((f) => ({ ...f, [campo]: valor }));
  // Sem data escolhida, os campos mostram o período que o servidor usou (hoje e ontem). A primeira
  // mudança fixa as duas pontas, para a outra não andar sozinha.
  const mudarData = (campo, valor) => setFiltros((f) => (valor
    ? { ...f, start: f.start || lista?.start || '', end: f.end || lista?.end || '', [campo]: valor }
    : { ...f, start: '', end: '' }));
  const pedidos = lista?.orders || [];
  return (
    <Layout title="Histórico de pedidos">
      <div className="mx-auto max-w-5xl space-y-4">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-3.5 h-5 w-5 text-muted-foreground" aria-hidden="true" />
          <Input className="h-12 pl-10 text-base" type="search" value={texto} onChange={(e) => setTexto(e.target.value)}
            aria-label="Buscar pedido" placeholder="EM-0011, nome, telefone ou rua" data-testid="historico-busca" />
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm">De
            <input type="date" className={`${SELETOR} mt-1 block`} value={filtros.start || lista?.start || ''} disabled={!!busca}
              onChange={(e) => mudarData('start', e.target.value)} data-testid="historico-de" />
          </label>
          <label className="text-sm">Até
            <input type="date" className={`${SELETOR} mt-1 block`} value={filtros.end || lista?.end || ''} disabled={!!busca}
              onChange={(e) => mudarData('end', e.target.value)} data-testid="historico-ate" />
          </label>
          <label className="text-sm">Origem
            <select className={`${SELETOR} mt-1 block`} value={filtros.origin} onChange={(e) => mudar('origin', e.target.value)} data-testid="historico-origem">
              {ORIGENS.map(([v, nome]) => <option key={v} value={v}>{nome}</option>)}
            </select>
          </label>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Tipo do pedido">
            {FILTROS_TIPO.map(([v, nome]) => (
              <Button key={v} type="button" className="min-h-11" variant={filtros.kind === v ? 'default' : 'outline'}
                aria-pressed={filtros.kind === v} onClick={() => mudar('kind', v)} data-testid={`historico-tipo-${v || 'todos'}`}>{nome}</Button>
            ))}
          </div>
        </div>
        <p className="text-sm text-muted-foreground" role="status" data-testid="historico-resumo">
          {carregando ? 'Carregando...' : lista ? `${lista.total} pedido(s) ${lista.all_days ? 'em todos os dias' : 'no período'}. O dia vira de madrugada, junto com a numeração.` : ''}
        </p>
        {erro && (
          <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg border border-destructive p-3 text-sm">
            <span>{erro}</span><Button size="sm" variant="outline" onClick={() => setTentativa((n) => n + 1)}>Tentar de novo</Button>
          </div>
        )}
        {lista && !carregando && pedidos.length === 0 && (
          <p className="rounded-lg border p-6 text-center" data-testid="historico-vazio">
            {lista.all_days ? 'Nenhum pedido fechado com essa busca. Confira o código ou tente o telefone.' : 'Nenhum pedido fechado nesse período.'}
          </p>
        )}
        <ul className="space-y-2">{pedidos.map((o) => <Linha key={o.id} o={o} onAbrir={setAberto} />)}</ul>
        {lista?.has_more && (
          <Button variant="outline" className="min-h-11 w-full" disabled={carregando} onClick={() => buscar(lista.page + 1)} data-testid="historico-mais">
            Mostrar mais pedidos
          </Button>
        )}
      </div>
      <Dialog open={!!aberto} onOpenChange={(v) => { if (!v) setAberto(null); }}>
        <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle className="font-sans text-3xl font-black">{aberto ? codigos(aberto).grande : ''}</DialogTitle>
            <DialogDescription>{aberto ? [codigos(aberto).menor, 'só consulta'].filter(Boolean).join(' · ') : ''}</DialogDescription>
          </DialogHeader>
          {erroDetalhe ? <p role="alert" className="text-sm">{erroDetalhe}</p>
            : detalhe ? <Detalhe dados={detalhe} /> : <p className="text-sm">Carregando...</p>}
        </DialogContent>
      </Dialog>
    </Layout>
  );
}
