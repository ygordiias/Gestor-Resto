// Entregas do site: o que cobrar em cada uma (texto do servidor), saída, volta e acerto do motoboy por forma
// de pagamento. Enquanto o motoboy não tem tela própria (plano de entregas, M2), é esta tela que ele vê no Caixa.
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Bike, CupSoda } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from './ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from './ui/dialog';
import { TrocoDelivery, pagaEmDinheiroNaEntrega } from './TrocoDelivery';
import { ordersAPI } from '../lib/api';
import { apiError, formatTime } from '../lib/billing';
import { formatarTelefone } from '../lib/telefone';
import { formatCurrency } from '../lib/utils';

const FORMAS = { credit: 'Crédito', debit: 'Débito', voucher: 'Voucher', pix: 'Pix', cash: 'Dinheiro' };

export const entregaDoSite = (o) => Boolean(o) && o.source === 'online' && o.origin === 'web' && !o.external_source
  && o.delivery_type === 'delivery' && !o.is_closed && o.status !== 'cancelled' && !o.is_test;

// Sempre o texto inteiro: a borda só destaca, nunca é a única informação.
export function AvisoCobranca({ order, pequeno = false }) {
  const texto = order?.charge?.text;
  if (!texto) return null;
  return (
    <p data-testid="aviso-cobranca"
      className={`rounded border-2 border-foreground bg-background font-bold text-foreground ${pequeno ? 'mt-2 px-2 py-1 text-xs' : 'p-2 text-base'}`}>
      {texto}
    </p>
  );
}

// Lata, garrafa e 2 L do pedido do site: quem pega é o caixa (texto do servidor, bebidas_caixa.py).
export function AvisoBebidas({ order, pequeno = false }) {
  if (!order?.pick_drinks) return null;
  return (
    <p data-testid="aviso-bebidas"
      className={`flex items-start gap-2 rounded border-2 border-dashed border-foreground bg-background font-bold text-foreground ${pequeno ? 'mt-2 px-2 py-1 text-xs' : 'p-2 text-base'}`}>
      <CupSoda className={pequeno ? 'h-4 w-4 shrink-0' : 'h-5 w-5 shrink-0'} aria-hidden="true" />{order.pick_drinks}
    </p>
  );
}

export function EntregaAcoes({ order, register, onDone }) {
  const [ocupado, setOcupado] = useState(false);
  const [outra, setOutra] = useState(false);
  if (!entregaDoSite(order)) return null;
  if (pagaEmDinheiroNaEntrega(order)) return <TrocoDelivery order={order} register={register} onDone={onDone} />;
  const rodar = async (fn, ok) => {
    setOcupado(true);
    try {
      await fn();
      toast.success(ok);
      await onDone?.();
    } catch (e) {
      toast.error(apiError(e, 'Não foi possível registrar'));
      if (e?.response?.status === 409) await onDone?.(); // já fechado por outro caixa: atualiza a tela
    } finally {
      setOcupado(false);
    }
  };
  const voltou = (method) => rodar(() => ordersAPI.deliveryReturn(order.id, method), 'Entrega concluída · pedido fechado');
  const cobrar = order.charge?.collect !== false;
  const semTipo = cobrar && !FORMAS[order.payment_method]; // "cartão" antigo ou Pix vencido: perguntar
  if (!order.delivery_out_at) {
    return (
      <Button className="min-h-11 w-full" disabled={ocupado} data-testid="entrega-saiu"
        onClick={() => rodar(() => ordersAPI.deliveryDispatch(order.id), 'Saída registrada: o cliente já vê "Saiu para entrega"')}>
        Saiu para entrega
      </Button>
    );
  }
  return (
    <div className="space-y-2" data-testid="entrega-na-rua">
      <p className="text-sm">Saiu às {formatTime(order.delivery_out_at)} ({order.delivery_out_by_name}).</p>
      {!semTipo && (
        <Button className="min-h-11 w-full whitespace-normal" disabled={ocupado || !register} onClick={() => voltou()} data-testid="entrega-voltou"
          title={register ? '' : 'Abra o caixa para receber'}>
          {cobrar ? `Motoboy voltou · recebido em ${FORMAS[order.payment_method]}` : 'Motoboy voltou · entregue'}
        </Button>
      )}
      {cobrar && !semTipo && !outra && (
        <Button variant="outline" size="sm" className="w-full" onClick={() => setOutra(true)} data-testid="outra-forma">
          O cliente pagou de outra forma
        </Button>
      )}
      {(semTipo || (cobrar && outra)) && (
        <div className="space-y-1">
          <p className="text-sm font-medium">Motoboy voltou. Como o cliente pagou?</p>
          <div className="grid grid-cols-2 gap-2">
            {Object.entries(FORMAS).filter(([k]) => k !== order.payment_method).map(([k, nome]) => (
              <Button key={k} variant="outline" className="min-h-11" disabled={ocupado || !register} onClick={() => voltou(k)}
                data-testid={`voltou-${k}`}>{nome}</Button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function Cartao({ order, register, onDone }) {
  return (
    <li className="space-y-2 rounded-lg border p-3" data-testid={`entrega-${order.id}`}>
      <p className="font-bold">
        <span className="block text-2xl font-black leading-tight">{order.order_code}</span>
        {order.order_number != null ? `Nº ${order.order_number} · ` : ''}{order.customer_name}
      </p>
      <AvisoBebidas order={order} />
      <AvisoCobranca order={order} />
      <div className="text-sm">
        <p>{order.address}{order.delivery_zone?.name ? ` · ${order.delivery_zone.name}` : ''}</p>
        {order.customer_phone && (
          <a className="inline-flex min-h-11 items-center underline" href={`tel:${order.customer_phone}`}>
            Ligar: {formatarTelefone(order.customer_phone)}
          </a>
        )}
        <p>Cozinha: {{ pending: 'aguardando', preparing: 'em preparo', ready: 'PRONTO' }[order.step] || 'saiu'}</p>
      </div>
      <EntregaAcoes order={order} register={register} onDone={onDone} />
    </li>
  );
}

function Formas({ titulo, linhas, vazio, testId }) {
  return (
    <div className="rounded border p-3 text-sm" data-testid={testId}>
      <p className="mb-1 font-bold">{titulo}</p>
      {linhas.length === 0 ? <p className="text-muted-foreground">{vazio}</p> : linhas.map((l) => (
        <p key={l.label} className="flex justify-between gap-2">
          <span>{l.label} ({l.orders})</span><strong>{formatCurrency(l.amount)}</strong>
        </p>
      ))}
    </div>
  );
}

export function EntregasPainel({ pedidos, register, onMudou }) {
  const [aberto, setAberto] = useState(false);
  const [quadro, setQuadro] = useState(null);
  const [erro, setErro] = useState('');
  const entregas = useMemo(() => (pedidos || []).filter(entregaDoSite), [pedidos]);
  const buscar = useCallback(async () => {
    try {
      const { data } = await ordersAPI.deliverySettlement();
      setQuadro(data);
      setErro('');
    } catch (e) {
      setErro(apiError(e, 'Não foi possível carregar as entregas'));
    }
  }, []);
  // Busca ao abrir e sempre que a lista do Caixa muda (pedido novo, pronto, fechado).
  useEffect(() => { if (aberto) buscar(); }, [aberto, pedidos, buscar]);
  const depois = async () => { await onMudou?.(); await buscar(); };
  const secao = (titulo, lista, vazio, testId) => (
    <section data-testid={testId}>
      <h3 className="mb-2 font-bold">{titulo} ({lista.length})</h3>
      {lista.length === 0 ? <p className="text-sm text-muted-foreground">{vazio}</p>
        : <ul className="space-y-3">{lista.map((o) => <Cartao key={o.id} order={o} register={register} onDone={depois} />)}</ul>}
    </section>
  );
  return (
    <>
      <Button size="sm" variant="outline" onClick={() => setAberto(true)} data-testid="entregas-btn">
        <Bike className="mr-1 h-4 w-4" aria-hidden="true" /> Entregas ({entregas.length})
      </Button>
      <Dialog open={aberto} onOpenChange={setAberto}>
        <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Entregas do site</DialogTitle>
            <DialogDescription>O que cobrar em cada entrega e o acerto do motoboy.</DialogDescription>
          </DialogHeader>
          {erro && <p role="alert" className="text-sm font-medium">{erro}</p>}
          {quadro && (
            <div className="space-y-5">
              {secao('Para sair', quadro.waiting, 'Nenhuma entrega esperando.', 'entregas-para-sair')}
              {secao('Na rua', quadro.out, 'Nenhuma entrega na rua.', 'entregas-na-rua')}
              <section className="space-y-2">
                <h3 className="font-bold">Acerto do motoboy</h3>
                <Formas titulo="Falta receber (na rua)" linhas={quadro.to_receive} vazio="Nada a receber." testId="acerto-falta" />
                <Formas titulo="Recebido neste caixa" linhas={quadro.received} testId="acerto-recebido"
                  vazio={quadro.register_open ? 'Nada recebido ainda.' : 'Abra o caixa para ver.'} />
                <p className="text-xs text-muted-foreground">Dinheiro sem contar o troco que saiu da gaveta.</p>
              </section>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
