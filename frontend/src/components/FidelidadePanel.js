// Configurações › Cupons e pontos (site). Nasce tudo desligado; ligar pede confirmação.
// Estado sempre com ícone + palavra: o dono e parte da equipe são daltônicos.
import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle, CheckCircle2, Gift, KeyRound, Loader2, Pencil, Plus, Power, Search, Sparkles, Ticket, XCircle,
} from 'lucide-react';
import { toast } from 'sonner';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from './ui/card';
import { Badge } from './ui/badge';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/dialog';
import { loyaltyAPI, productsAPI } from '../lib/api';
import { apiError } from '../lib/billing';
import { formatCurrency } from '../lib/utils';
import { formatarTelefone, telefoneValido } from '../lib/telefone';
import {
  dataBR, faixaDePontos, hojeSaoPaulo, lista, montarCupom, montarRecompensa, situacaoCupom,
} from '../lib/fidelidade';

const CHAVES = [
  { campo: 'cupons_ativo', nome: 'Cupons', verbo: 'cupons', Icone: Ticket,
    explica: 'O cliente escolhe o cupom no site e ganha o desconto nos itens.',
    aoLigar: 'A aba Cupons abre no site na hora. Todo cupom ligado e dentro da data aparece para todos os clientes.' },
  { campo: 'pontos_ativo', nome: 'Pontos', verbo: 'pontos', Icone: Gift,
    explica: 'O cliente junta pontos nos pedidos do site e troca por recompensas.',
    aoLigar: 'Os pedidos do site feitos a partir de agora passam a dar pontos, e as recompensas ligadas aparecem para troca.' },
];

const texto = (v) => (v == null ? '' : String(v).replace('.', ','));
const cupomNovo = () => ({
  codigo: '', titulo: '', percentual: '', minimo: '', inicio: hojeSaoPaulo(), fim: hojeSaoPaulo(), limite_total: '', ativo: false,
});
const recompensaNova = () => ({ product_id: '', pontos: '', dinheiro: '', ativo: false });

function Estado({ ligado, grande }) {
  const Icone = ligado ? CheckCircle2 : XCircle;
  return (
    <span className={`inline-flex items-center gap-1.5 font-bold ${grande ? 'text-2xl font-heading' : 'text-xs'}`}>
      <Icone className={grande ? 'h-7 w-7' : 'h-4 w-4'} />{ligado ? 'LIGADO' : 'DESLIGADO'}
    </span>
  );
}

function Campo({ id, label, dica, className = '', ...props }) {
  return (
    <div className={`space-y-1 ${className}`}>
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} data-testid={id} {...props} />
      {dica && <p className="text-xs text-muted-foreground">{dica}</p>}
    </div>
  );
}

export default function FidelidadePanel() {
  const [config, setConfig] = useState(null);
  const [cupons, setCupons] = useState([]);
  const [recompensas, setRecompensas] = useState([]);
  const [produtos, setProdutos] = useState([]);
  const [erro, setErro] = useState('');
  const [ocupado, setOcupado] = useState(false);
  const [confirmar, setConfirmar] = useState(null); // { titulo, texto, botao, acao }
  const [cupom, setCupom] = useState(null); // null = formulário fechado
  const [recompensa, setRecompensa] = useState(null);
  const [ignorados, setIgnorados] = useState([]); // exemplos que o servidor não criou
  const [telefone, setTelefone] = useState('');
  const [contas, setContas] = useState(null); // null = ainda não buscou

  const carregar = useCallback(async () => {
    try {
      const [c, cs, rs, ps] = await Promise.all([
        loyaltyAPI.getConfig(), loyaltyAPI.listCoupons(), loyaltyAPI.listRewards(), productsAPI.getAll(),
      ]);
      setConfig(c.data);
      setCupons(lista(cs.data, 'cupons'));
      setRecompensas([...lista(rs.data, 'recompensas')].sort((a, b) => a.pontos - b.pontos));
      setProdutos([...(ps.data || [])].sort((a, b) => a.name.localeCompare(b.name, 'pt-BR')));
      setErro('');
    } catch (e) {
      setErro(apiError(e, 'Não deu para carregar os cupons e pontos'));
    }
  }, []);

  useEffect(() => { carregar(); }, [carregar]);

  // Roda uma gravação por vez; devolve true se deu certo.
  const gravar = async (acao, sucesso, falha) => {
    setOcupado(true);
    try {
      const res = await acao();
      toast.success(typeof sucesso === 'function' ? sucesso(res?.data) : sucesso);
      await carregar();
      return true;
    } catch (e) {
      toast.error(apiError(e, falha));
      return false;
    } finally {
      setOcupado(false);
    }
  };

  if (erro && !config) {
    return (
      <Card data-testid="fidelidade-erro">
        <CardContent className="p-6 space-y-3">
          <p className="flex items-start gap-2 font-medium"><AlertTriangle className="h-5 w-5 shrink-0" />{erro}</p>
          <Button variant="outline" onClick={carregar}>Tentar de novo</Button>
        </CardContent>
      </Card>
    );
  }
  if (!config) {
    return <div className="flex justify-center py-10"><Loader2 className="h-6 w-6 animate-spin text-primary" /></div>;
  }

  const nomeDoProduto = (r) => produtos.find((p) => p.id === r.product_id)?.name || r.nome || 'Produto removido';

  const mudarChave = (chave, ligar) => gravar(
    () => loyaltyAPI.saveConfig({
      cupons_ativo: !!config.cupons_ativo, pontos_ativo: !!config.pontos_ativo,
      pontos_por_real: config.pontos_por_real ?? 1, [chave.campo]: ligar,
    }),
    `${chave.nome}: ${ligar ? 'LIGADO' : 'DESLIGADO'}`, `Não deu para ${ligar ? 'ligar' : 'desligar'} os ${chave.verbo}`,
  );

  const tocarChave = (chave) => {
    if (config[chave.campo]) { mudarChave(chave, false); return; }
    const vazio = chave.campo === 'cupons_ativo'
      ? !cupons.some((c) => situacaoCupom(c) === 'Valendo') && 'Atenção: nenhum cupom está valendo agora.'
      : !recompensas.some((r) => r.ativo) && 'Atenção: nenhuma recompensa está ligada. O cliente junta pontos, mas não tem o que trocar.';
    setConfirmar({
      titulo: `Ligar os ${chave.verbo} no site?`, texto: chave.aoLigar, aviso: vazio || '',
      botao: `Sim, ligar os ${chave.verbo}`, acao: () => mudarChave(chave, true),
    });
  };

  const salvarCupom = async () => {
    const { data, error } = montarCupom(cupom);
    if (error) { toast.error(error); return; }
    const ok = await gravar(
      () => (cupom.id ? loyaltyAPI.updateCoupon(cupom.id, data) : loyaltyAPI.createCoupon(data)),
      cupom.id ? `Cupom ${data.codigo} atualizado` : `Cupom ${data.codigo} criado`, 'Erro ao salvar o cupom',
    );
    if (ok) setCupom(null);
  };

  const salvarRecompensa = async () => {
    const { data, error } = montarRecompensa(recompensa);
    if (error) { toast.error(error); return; }
    const ok = await gravar(
      () => (recompensa.id ? loyaltyAPI.updateReward(recompensa.id, data) : loyaltyAPI.createReward(data)),
      recompensa.id ? 'Recompensa atualizada' : 'Recompensa criada', 'Erro ao salvar a recompensa',
    );
    if (ok) setRecompensa(null);
  };

  const alternarCupom = (c) => gravar(
    () => loyaltyAPI.updateCoupon(c.id, {
      codigo: c.codigo, titulo: c.titulo, percentual: c.percentual, minimo: c.minimo ?? 0,
      inicio: c.inicio, fim: c.fim, limite_total: c.limite_total ?? null, ativo: !c.ativo,
    }),
    `Cupom ${c.codigo}: ${c.ativo ? 'DESLIGADO' : 'LIGADO'}`, 'Erro ao mudar o cupom',
  );
  const alternarRecompensa = (r) => gravar(
    () => loyaltyAPI.updateReward(r.id, { product_id: r.product_id, pontos: r.pontos, dinheiro: r.dinheiro, ativo: !r.ativo }),
    `${nomeDoProduto(r)}: ${r.ativo ? 'DESLIGADO' : 'LIGADO'}`, 'Erro ao mudar a recompensa',
  );

  const criarExemplos = () => gravar(
    () => loyaltyAPI.createExamples(),
    (data) => {
      setIgnorados(data?.ignoradas || []);
      const n = (data?.criadas || []).length;
      return n ? `Exemplos criados: ${n}, todos desligados. Confira e ligue os que quiser.` : 'Nenhum exemplo novo para criar';
    }, 'Erro ao criar os exemplos',
  );

  const buscarConta = async (e) => {
    e?.preventDefault();
    if (!telefoneValido(telefone)) { toast.error('Digite o telefone com DDD, ex.: (16) 99999-9999'); return; }
    setOcupado(true);
    setContas(null);
    try {
      const { data } = await loyaltyAPI.findAccounts(telefone.replace(/\D/g, ''));
      setContas(data?.telefone ? [data] : lista(data, 'contas'));
    } catch (err) {
      if (err?.response?.status === 404) setContas([]);
      else toast.error(apiError(err, 'Erro ao buscar a conta'));
    } finally {
      setOcupado(false);
    }
  };

  const pedirZerarPin = (conta) => setConfirmar({
    titulo: 'Zerar o PIN desta conta?',
    texto: `${conta.nome || 'Cliente'}, ${formatarTelefone(conta.telefone)}. O PIN atual para de funcionar e os pontos continuam na conta. `
      + 'Para criar outro PIN, o cliente precisa fazer um novo pedido no site com este telefone.',
    botao: 'Sim, zerar o PIN',
    acao: () => gravar(() => loyaltyAPI.resetPin(conta.telefone), 'PIN zerado', 'Erro ao zerar o PIN'),
  });

  const mudarCupom = (campo) => (e) => setCupom({ ...cupom, [campo]: e.target.value });
  const mudarRecompensa = (campo) => (e) => setRecompensa({ ...recompensa, [campo]: e.target.value });

  return (
    <div className="space-y-6" data-testid="fidelidade-panel">
      <div className="grid sm:grid-cols-2 gap-4">
        {CHAVES.map((chave) => {
          const ligado = !!config[chave.campo];
          return (
            <Card key={chave.campo} className={ligado ? 'border-2 border-primary' : 'border-2 border-dashed'}
              data-testid={`chave-${chave.campo}`}>
              <CardContent className="p-5 space-y-3">
                <p className="flex items-center gap-2 font-heading text-lg"><chave.Icone className="h-5 w-5" />{chave.nome}</p>
                <Estado ligado={ligado} grande />
                <p className="text-sm text-muted-foreground">{chave.explica}</p>
                <Button className="w-full h-14 text-base font-bold" variant={ligado ? 'outline' : 'default'} disabled={ocupado}
                  onClick={() => tocarChave(chave)} data-testid={`botao-${chave.campo}`}>
                  <Power className="h-5 w-5 mr-2" />{ligado ? 'Desligar' : 'Ligar'} {chave.verbo}
                </Button>
              </CardContent>
            </Card>
          );
        })}
      </div>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2 space-y-0">
          <div>
            <CardTitle className="font-heading flex items-center gap-2"><Ticket className="h-5 w-5" />Cupons</CardTitle>
            <CardDescription>Cada telefone usa o mesmo cupom uma vez. Não soma com promoção nem com troca de pontos.</CardDescription>
          </div>
          <Button onClick={() => setCupom(cupomNovo())} data-testid="cupom-novo"><Plus className="h-4 w-4 mr-2" />Novo cupom</Button>
        </CardHeader>
        <CardContent className="space-y-2">
          {cupons.length === 0 && <p className="text-sm text-muted-foreground">Nenhum cupom criado.</p>}
          {cupons.map((c) => (
            <div key={c.id} className="flex flex-col sm:flex-row sm:items-center gap-3 rounded border p-3" data-testid={`cupom-${c.id}`}>
              <div className="flex-1 min-w-0 text-sm space-y-0.5">
                <p className="flex flex-wrap items-center gap-2">
                  <span className="font-bold break-all">{c.codigo}</span><Badge variant="outline">{situacaoCupom(c)}</Badge>
                </p>
                <p>{c.titulo}</p>
                <p className="text-xs text-muted-foreground">
                  {c.percentual}% de desconto · {Number(c.minimo) > 0 ? `pedido a partir de ${formatCurrency(c.minimo)}` : 'sem pedido mínimo'}
                </p>
                <p className="text-xs text-muted-foreground">
                  {dataBR(c.inicio)} a {dataBR(c.fim)} · usos: {c.usos || 0}{c.limite_total != null ? ` de ${c.limite_total}` : ' (sem limite)'}
                </p>
              </div>
              <Linha ligado={c.ativo} ocupado={ocupado} onAlternar={() => alternarCupom(c)} nome={c.codigo} testid={`cupom-ativo-${c.id}`}
                onEditar={() => setCupom({ ...c, minimo: Number(c.minimo) > 0 ? texto(c.minimo) : '', limite_total: c.limite_total ?? '' })} />
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2 space-y-0">
          <div>
            <CardTitle className="font-heading flex items-center gap-2"><Gift className="h-5 w-5" />Recompensas</CardTitle>
            <CardDescription>O cliente ganha {texto(config.pontos_por_real ?? 1)} ponto por R$ 1,00 no site, sem contar a entrega.</CardDescription>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={criarExemplos} disabled={ocupado} data-testid="recompensa-exemplos">
              <Sparkles className="h-4 w-4 mr-2" />Criar exemplos
            </Button>
            <Button onClick={() => setRecompensa(recompensaNova())} data-testid="recompensa-nova"><Plus className="h-4 w-4 mr-2" />Nova recompensa</Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-2">
          {ignorados.length > 0 && (
            <div className="rounded border p-3 text-sm" role="status" data-testid="exemplos-ignorados">
              <p className="flex items-center gap-2 font-medium"><AlertTriangle className="h-4 w-4 shrink-0" />Exemplos que não foram criados</p>
              {ignorados.map((x, i) => <p key={`${x.nome}-${i}`} className="text-muted-foreground">{x.nome}: {x.motivo}</p>)}
            </div>
          )}
          {recompensas.length === 0 && (
            <p className="text-sm text-muted-foreground">Nenhuma recompensa criada. "Criar exemplos" monta uma lista desligada para você ajustar.</p>
          )}
          {recompensas.map((r) => (
            <div key={r.id} className="flex flex-col sm:flex-row sm:items-center gap-3 rounded border p-3" data-testid={`recompensa-${r.id}`}>
              <div className="flex-1 min-w-0 text-sm space-y-0.5">
                <p className="font-medium">{nomeDoProduto(r)}</p>
                <p>{r.pontos} pontos {Number(r.dinheiro) > 0 ? `+ ${formatCurrency(r.dinheiro)}` : '(grátis)'}</p>
                <p className="text-xs text-muted-foreground">Faixa: {faixaDePontos(r.pontos) || 'fora das faixas'}</p>
              </div>
              <Linha ligado={r.ativo} ocupado={ocupado} onAlternar={() => alternarRecompensa(r)} nome={nomeDoProduto(r)} testid={`recompensa-ativo-${r.id}`}
                onEditar={() => setRecompensa({ ...r, pontos: String(r.pontos), dinheiro: Number(r.dinheiro) > 0 ? texto(r.dinheiro) : '' })} />
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="font-heading flex items-center gap-2"><KeyRound className="h-5 w-5" />Conta do cliente</CardTitle>
          <CardDescription>Cliente esqueceu o PIN? Busque pelo telefone e zere.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <form onSubmit={buscarConta} className="flex flex-wrap items-end gap-2">
            <Campo id="conta-telefone" label="Telefone com DDD" type="tel" inputMode="tel" placeholder="(16) 99999-9999" className="flex-1 min-w-[12rem]"
              value={telefone} onChange={(e) => { setTelefone(formatarTelefone(e.target.value)); setContas(null); }} />
            <Button type="submit" variant="outline" disabled={ocupado} data-testid="conta-buscar"><Search className="h-4 w-4 mr-2" />Buscar</Button>
          </form>
          {contas?.length === 0 && <p className="text-sm" data-testid="conta-vazia">Nenhuma conta de pontos com esse telefone.</p>}
          {(contas || []).map((conta) => (
            <div key={conta.telefone} className="flex flex-col sm:flex-row sm:items-center gap-3 rounded border p-3" data-testid="conta-resultado">
              <div className="flex-1 text-sm">
                <p className="font-medium">{conta.nome || 'Sem nome'}</p>
                <p>{formatarTelefone(conta.telefone)} · {conta.saldo ?? 0} pontos</p>
              </div>
              <Button variant="outline" disabled={ocupado} onClick={() => pedirZerarPin(conta)} data-testid="conta-zerar-pin">
                <KeyRound className="h-4 w-4 mr-2" />Zerar PIN
              </Button>
            </div>
          ))}
        </CardContent>
      </Card>

      <Dialog open={!!confirmar} onOpenChange={(aberto) => { if (!aberto) setConfirmar(null); }}>
        <DialogContent className="max-w-md">
          {confirmar && (
            <>
              <DialogHeader>
                <DialogTitle className="font-heading">{confirmar.titulo}</DialogTitle>
                <DialogDescription>{confirmar.texto}</DialogDescription>
              </DialogHeader>
              {confirmar.aviso && (
                <p className="flex items-start gap-2 text-sm font-medium" data-testid="confirmar-aviso">
                  <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />{confirmar.aviso}
                </p>
              )}
              <DialogFooter className="gap-2">
                <Button variant="outline" onClick={() => setConfirmar(null)} data-testid="confirmar-nao">Agora não</Button>
                <Button onClick={() => { const { acao } = confirmar; setConfirmar(null); acao(); }} data-testid="confirmar-sim">{confirmar.botao}</Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={!!cupom} onOpenChange={(aberto) => { if (!aberto) setCupom(null); }}>
        <DialogContent className="max-w-lg max-h-[90vh] overflow-y-auto">
          {cupom && (
            <>
              <DialogHeader>
                <DialogTitle className="font-heading">{cupom.id ? 'Editar cupom' : 'Novo cupom'}</DialogTitle>
                <DialogDescription>Vale para os itens do pedido no site, sem contar a entrega.</DialogDescription>
              </DialogHeader>
              <div className="grid grid-cols-2 gap-3">
                <Campo id="cupom-codigo" label="Código" className="col-span-2" maxLength={20} autoCapitalize="characters" placeholder="BEMVINDO10"
                  value={cupom.codigo} onChange={(e) => setCupom({ ...cupom, codigo: e.target.value.toUpperCase() })} dica="Só letras e números, de 3 a 20." />
                <Campo id="cupom-titulo" label="Título que o cliente vê" className="col-span-2" placeholder="10% no pedido pelo site" value={cupom.titulo} onChange={mudarCupom('titulo')} />
                <Campo id="cupom-percentual" label="Desconto (%)" inputMode="numeric" placeholder="10" value={cupom.percentual} onChange={mudarCupom('percentual')} dica="De 1 a 90." />
                <Campo id="cupom-minimo" label="Pedido mínimo (R$)" inputMode="decimal" placeholder="50,00" value={cupom.minimo} onChange={mudarCupom('minimo')} dica="Vazio = sem mínimo." />
                <Campo id="cupom-inicio" label="Primeiro dia" type="date" value={String(cupom.inicio || '').slice(0, 10)} onChange={mudarCupom('inicio')} />
                <Campo id="cupom-fim" label="Último dia" type="date" value={String(cupom.fim || '').slice(0, 10)} onChange={mudarCupom('fim')} />
                <Campo id="cupom-limite" label="Limite de usos no total" className="col-span-2" inputMode="numeric" value={cupom.limite_total} onChange={mudarCupom('limite_total')} dica="Vazio = sem limite." />
              </div>
              <Ativar marcado={cupom.ativo} onChange={(ativo) => setCupom({ ...cupom, ativo })} testid="cupom-form-ativo" />
              <DialogFooter className="gap-2">
                <Button variant="outline" onClick={() => setCupom(null)}>Cancelar</Button>
                <Button onClick={salvarCupom} disabled={ocupado} data-testid="cupom-salvar">Salvar cupom</Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={!!recompensa} onOpenChange={(aberto) => { if (!aberto) setRecompensa(null); }}>
        <DialogContent className="max-w-lg max-h-[90vh] overflow-y-auto">
          {recompensa && (
            <>
              <DialogHeader>
                <DialogTitle className="font-heading">{recompensa.id ? 'Editar recompensa' : 'Nova recompensa'}</DialogTitle>
                <DialogDescription>O cliente troca os pontos pelo produto. Se quiser, ele também paga uma parte em dinheiro.</DialogDescription>
              </DialogHeader>
              <div className="grid grid-cols-2 gap-3">
                <div className="col-span-2 space-y-1">
                  <Label htmlFor="recompensa-produto">Produto</Label>
                  <select id="recompensa-produto" data-testid="recompensa-produto" value={recompensa.product_id} onChange={mudarRecompensa('product_id')}
                    className="w-full h-10 rounded-md border bg-background px-3 text-sm">
                    <option value="">Escolha o produto</option>
                    {produtos.map((p) => <option key={p.id} value={p.id}>{p.name} · {formatCurrency(p.site_price ?? p.price)}</option>)}
                  </select>
                </div>
                <Campo id="recompensa-pontos" label="Pontos" inputMode="numeric" placeholder="120" value={recompensa.pontos} onChange={mudarRecompensa('pontos')} dica="De 10 a 500." />
                <Campo id="recompensa-dinheiro" label="Mais dinheiro (R$)" inputMode="decimal" placeholder="20,00" value={recompensa.dinheiro} onChange={mudarRecompensa('dinheiro')} dica="Vazio = grátis." />
              </div>
              <p className="text-sm" data-testid="recompensa-faixa">
                Faixa no site: <strong>{faixaDePontos(recompensa.pontos) || 'digite de 10 a 500 pontos'}</strong>
              </p>
              <Ativar marcado={recompensa.ativo} onChange={(ativo) => setRecompensa({ ...recompensa, ativo })} testid="recompensa-form-ativo" />
              <DialogFooter className="gap-2">
                <Button variant="outline" onClick={() => setRecompensa(null)}>Cancelar</Button>
                <Button onClick={salvarRecompensa} disabled={ocupado} data-testid="recompensa-salvar">Salvar recompensa</Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Linha({ ligado, ocupado, onAlternar, onEditar, nome, testid }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="w-full sm:w-28"><Estado ligado={!!ligado} /></span>
      <Button size="sm" variant="outline" disabled={ocupado} onClick={onAlternar} data-testid={testid} aria-label={`${ligado ? 'Desligar' : 'Ligar'} ${nome}`}>
        <Power className="h-3.5 w-3.5 mr-1" />{ligado ? 'Desligar' : 'Ligar'}
      </Button>
      <Button size="sm" variant="outline" disabled={ocupado} onClick={onEditar} aria-label={`Editar ${nome}`}>
        <Pencil className="h-3.5 w-3.5 mr-1" />Editar
      </Button>
    </div>
  );
}

function Ativar({ marcado, onChange, testid }) {
  return (
    <label className="flex items-center gap-2 text-sm font-medium">
      <input type="checkbox" className="h-5 w-5" checked={!!marcado} onChange={(e) => onChange(e.target.checked)} data-testid={testid} />
      Deixar ligado ao salvar
    </label>
  );
}
