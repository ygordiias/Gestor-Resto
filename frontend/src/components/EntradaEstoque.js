// Entrada no estoque por voz, texto ou nota. A fala vira texto no próprio navegador, o servidor
// separa os itens e a pessoa confere antes de salvar: nada entra sem confirmação.
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { AlertTriangle, CheckCircle2, Loader2, Mic, Square, Undo2, X } from 'lucide-react';
import { Card, CardContent, CardHeader, CardTitle } from './ui/card';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { stockAPI } from '../lib/api';
import { lerValor } from '../lib/notaCompra';

const selectClass = 'flex h-11 w-full rounded-md border border-input bg-background px-3 py-2 text-sm';
const Reconhecimento = () => (typeof window === 'undefined' ? null : window.SpeechRecognition || window.webkitSpeechRecognition || null);
const erroDaApi = (err, padrao) => {
  const d = err?.response?.data?.detail;
  return typeof d === 'string' ? d : err?.response ? padrao : 'Sem conexão com o servidor. Tente de novo.';
};

export const novoPedido = () => window.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;

const quantidadeDe = (l) => (typeof l.quantidade === 'number' ? l.quantidade : lerValor(l.quantidade));

// Linhas prontas para enviar; null quando um item escolhido está sem quantidade. Sem item escolhido, não entra.
export function linhasProntas(linhas) {
  const escolhidas = linhas.filter((l) => l.stock_item_id);
  if (escolhidas.some((l) => !(quantidadeDe(l) > 0))) return null;
  return escolhidas.map((l) => ({ stock_item_id: l.stock_item_id, quantidade: quantidadeDe(l), custo_total: l.custo_total || null,
    nome_lido: l.nome_lido || null, quantidade_lida: l.quantidade_lida || null }));
}

export function FalarItens({ onLinhas }) {
  const [texto, setTexto] = useState('');
  const [ouvindo, setOuvindo] = useState(false);
  const [parcial, setParcial] = useState('');
  const [lendo, setLendo] = useState(false);
  const motor = useRef(null);
  const quer = useRef(false);

  const parar = useCallback(() => {
    quer.current = false;
    try { motor.current?.stop(); } catch { /* já parou */ }
    setOuvindo(false);
  }, []);
  useEffect(() => () => {
    quer.current = false;
    try { motor.current?.abort(); } catch { /* já parou */ }
  }, []);

  // Uma frase por vez, religando sozinho: no Android o modo contínuo repete palavras.
  const ouvir = () => {
    const R = Reconhecimento();
    if (!R) return;
    const r = new R();
    r.lang = 'pt-BR';
    r.interimResults = true;
    r.onresult = (e) => {
      const ultimo = e.results[e.results.length - 1];
      const dito = ultimo[0].transcript.trim();
      if (ultimo.isFinal) {
        setParcial('');
        if (dito) setTexto((t) => (t.trim() ? `${t.trim()}\n${dito}` : dito));
      } else setParcial(dito);
    };
    r.onerror = (e) => {
      if (e.error === 'no-speech' || e.error === 'aborted') return;
      quer.current = false;
      toast.error(e.error === 'not-allowed' || e.error === 'service-not-allowed'
        ? 'O microfone está bloqueado. Libere nas configurações do navegador, ou use o microfone do teclado.'
        : 'Não deu para ouvir agora. Digite, ou use o microfone do teclado.');
    };
    r.onend = () => {
      setParcial('');
      if (!quer.current) { setOuvindo(false); return; }
      try { r.start(); } catch { quer.current = false; setOuvindo(false); }
    };
    motor.current = r;
    quer.current = true;
    try { r.start(); setOuvindo(true); } catch { quer.current = false; }
  };

  const entender = async () => {
    parar();
    setLendo(true);
    try {
      const { data } = await stockAPI.interpretar({ texto });
      if (!data.linhas.length) { toast.error('Não entendi nenhum item. Ex.: 24 guaraná, 12 monster mango loco'); return; }
      onLinhas(data);
      setTexto('');
    } catch (err) {
      toast.error(erroDaApi(err, 'Não deu para ler a lista'));
    } finally {
      setLendo(false);
    }
  };

  return (
    <div className="space-y-2">
      {Reconhecimento() && (
        <Button type="button" variant={ouvindo ? 'default' : 'outline'} className="h-12 w-full" onClick={ouvindo ? parar : ouvir} data-testid="falar">
          {ouvindo ? <><Square className="mr-2 h-5 w-5" />Ouvindo. Toque para parar</> : <><Mic className="mr-2 h-5 w-5" />Falar o que comprou</>}
        </Button>
      )}
      <textarea value={texto} onChange={(e) => setTexto(e.target.value)} rows={3} maxLength={4000} aria-label="O que foi comprado"
        placeholder="Ex.: 200 pão brioche, 24 guaraná antártica, 12 monster mango loco e 30 coca lata zero"
        className="w-full rounded-md border border-input bg-background px-3 py-2 text-base" data-testid="falado" />
      {parcial && <p className="text-sm text-muted-foreground" aria-live="polite">{parcial}…</p>}
      {texto.trim() && (
        <Button type="button" className="h-12 w-full" disabled={lendo} onClick={entender} data-testid="entender">
          {lendo ? <Loader2 className="h-5 w-5 animate-spin" /> : 'Montar a lista'}
        </Button>
      )}
    </div>
  );
}

export function LinhasEntrada({ linhas, itens, onChange }) {
  if (!linhas.length) return null;
  const mudar = (i, x) => onChange(linhas.map((l, k) => (k === i ? { ...l, ...x, conferir: false, aviso: null } : l)));
  const unidade = (id) => itens.find((s) => s.id === id)?.unidade || '';
  return (
    <ul className="divide-y" data-testid="linhas-entrada">
      {linhas.map((l, i) => (
        <li key={i} className="space-y-2 py-3 first:pt-0">
          <div className="flex items-center justify-between gap-2 text-sm">
            <span className="flex min-w-0 items-center gap-2">
              {!l.stock_item_id || l.conferir ? <AlertTriangle className="h-4 w-4 shrink-0" /> : <CheckCircle2 className="h-4 w-4 shrink-0" />}
              <span className="truncate">{l.lido}</span>
              <b className="shrink-0">{!l.stock_item_id ? 'Não entra' : l.conferir ? 'Confira' : 'Certo'}</b>
            </span>
            <Button type="button" size="sm" variant="ghost" aria-label={`Tirar ${l.lido}`} onClick={() => onChange(linhas.filter((_, k) => k !== i))}>
              <X className="h-4 w-4" />
            </Button>
          </div>
          {l.aviso && <p className="text-sm">{l.aviso}</p>}
          <div className="grid grid-cols-[1fr_7rem] gap-2">
            <select className={selectClass} aria-label={`Item do estoque para ${l.lido}`} value={l.stock_item_id || ''}
              onChange={(e) => mudar(i, { stock_item_id: e.target.value || null })}>
              <option value="">Não entra no estoque</option>
              {itens.map((s) => <option key={s.id} value={s.id}>{s.nome}</option>)}
            </select>
            <div className="relative">
              <Input inputMode="decimal" className="h-11 pr-9" aria-label={`Quantidade de ${l.lido}`} disabled={!l.stock_item_id}
                value={l.quantidade === null ? '' : String(l.quantidade).replace('.', ',')}
                onChange={(e) => mudar(i, { quantidade: e.target.value })} data-testid={`qtd-${i}`} />
              <span className="pointer-events-none absolute right-2 top-3 text-sm text-muted-foreground">{unidade(l.stock_item_id)}</span>
            </div>
          </div>
        </li>
      ))}
    </ul>
  );
}

export default function EntradaEstoque({ onSaved }) {
  const [entrada, setEntrada] = useState({ linhas: [], itens: [] });
  const [salvando, setSalvando] = useState(false);
  const [ultimas, setUltimas] = useState([]);
  const pedido = useRef(novoPedido());

  const carregar = useCallback(() => {
    stockAPI.entradas({ limit: 5 }).then(({ data }) => setUltimas(data)).catch(() => {});
  }, []);
  useEffect(carregar, [carregar]);

  const prontas = linhasProntas(entrada.linhas);
  const salvar = async () => {
    if (!prontas) { toast.error('Há item sem quantidade. Preencha ou tire da lista.'); return; }
    if (!prontas.length) { toast.error('Escolha pelo menos um item do estoque'); return; }
    setSalvando(true);
    try {
      await stockAPI.darEntrada({ request_id: pedido.current, origem: 'voz', linhas: prontas });
      toast.success(`Entrada de ${prontas.length} ${prontas.length === 1 ? 'item' : 'itens'} no estoque`);
      pedido.current = novoPedido();
      setEntrada({ linhas: [], itens: [] });
      carregar();
      onSaved?.();
    } catch (err) {
      toast.error(erroDaApi(err, 'Não deu para salvar a entrada'));
    } finally {
      setSalvando(false);
    }
  };
  const desfazer = async (e) => {
    if (!window.confirm('Desfazer esta entrada? As quantidades saem do estoque.')) return;
    try {
      await stockAPI.desfazerEntrada(e.id);
      toast.success('Entrada desfeita');
      carregar();
      onSaved?.();
    } catch (err) {
      toast.error(erroDaApi(err, 'Não deu para desfazer'));
    }
  };

  return (
    <Card data-testid="entrada-estoque">
      <CardHeader className="pb-2"><CardTitle className="text-lg">Entrada no estoque</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        <FalarItens onLinhas={(d) => setEntrada((x) => ({ itens: d.itens, linhas: [...x.linhas, ...d.linhas] }))} />
        <LinhasEntrada {...entrada} onChange={(linhas) => setEntrada((x) => ({ ...x, linhas }))} />
        {entrada.linhas.length > 0 && (
          <Button className="h-14 w-full text-lg" disabled={salvando} onClick={salvar} data-testid="salvar-entrada">
            {salvando ? <Loader2 className="h-5 w-5 animate-spin" /> : 'Somar no estoque'}
          </Button>
        )}
        {ultimas.length > 0 && (
          <div>
            <h3 className="text-sm font-medium">Últimas entradas</h3>
            <ul className="divide-y text-sm">
              {ultimas.map((e) => (
                <li key={e.id} className="flex items-start justify-between gap-3 py-2">
                  <div>
                    <div className={e.desfeita ? 'line-through' : ''}>{e.linhas.map((l) => `${l.quantidade.toLocaleString('pt-BR')} ${l.nome}`).join(', ')}</div>
                    <div className="text-xs text-muted-foreground">{new Date(e.criado_em).toLocaleString('pt-BR')} · {e.criado_por?.nome}{e.desfeita ? ' · desfeita' : ''}</div>
                  </div>
                  {!e.desfeita && <Button size="sm" variant="outline" onClick={() => desfazer(e)}><Undo2 className="mr-1 h-4 w-4" />Desfazer</Button>}
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
