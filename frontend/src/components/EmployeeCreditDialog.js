import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { toast } from 'sonner';
import api from '../lib/api';
import { useAuth } from '../contexts/AuthContext';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from './ui/dialog';
import { Tabs, TabsContent, TabsList, TabsTrigger } from './ui/tabs';
import {
  apiError, brDate, brTime, describeTx, downloadText, money, newRequestId, overviewCsv,
  printHtml, situation, statementCsv, statementPrintHtml, txNote,
} from '../lib/employeeCredit';

const select = 'w-full rounded-md border bg-background p-2';

function StatusBox({ emp }) {
  if (!emp) return <span className="text-sm">Selecione um funcionário para ver o limite.</span>;
  return (
    <div className="space-y-1 text-sm" data-testid="employee-credit-status">
      <div>Limite de {emp.month_label}: <strong>{money(emp.limit)}</strong> · Usado: {money(emp.used)}</div>
      <div>Disponível: <strong>{money(emp.available)}</strong> · Em aberto (total): {money(emp.outstanding_total)}</div>
      {emp.grace && !emp.blocked && (
        <div className="rounded bg-amber-100 px-2 py-1 font-medium text-amber-900" data-testid="employee-credit-grace">
          Aviso: {emp.grace.message}
        </div>
      )}
      {emp.blocked && (
        <div className="rounded bg-red-100 px-2 py-1 font-bold text-red-700" data-testid="employee-credit-blocked">
          {emp.block_reason}
        </div>
      )}
    </div>
  );
}

export default function EmployeeCreditDialog({ open, onOpenChange }) {
  const { user } = useAuth();
  const admin = user?.role === 'admin' || user?.role === 'superadmin';
  const [tab, setTab] = useState('lancar');
  const [busy, setBusy] = useState(false);
  const [overview, setOverview] = useState(null);
  const [period, setPeriod] = useState({ start: '', end: '' });
  const [products, setProducts] = useState([]);
  const [selectedId, setSelectedId] = useState('');

  // Lançar
  const [productId, setProductId] = useState('');
  const [qty, setQty] = useState(1);
  const [cart, setCart] = useState([]);
  const [blockInfo, setBlockInfo] = useState(null);
  const [exReason, setExReason] = useState('');
  const [exEmail, setExEmail] = useState('');
  const [exPassword, setExPassword] = useState('');
  const purchaseIdRef = useRef(null);

  // Extrato e quitação
  const [statement, setStatement] = useState(null);
  const [stPeriod, setStPeriod] = useState({ start: '', end: '' });
  const [payValue, setPayValue] = useState('');
  const [payMethod, setPayMethod] = useState('cash');
  const [payNote, setPayNote] = useState('');
  const settleIdRef = useRef(null);

  // Cadastro
  const [staffName, setStaffName] = useState('');
  const [staffLimit, setStaffLimit] = useState('200');
  const [staffDiscount, setStaffDiscount] = useState('0');
  const [editLimit, setEditLimit] = useState('');
  const [editDiscount, setEditDiscount] = useState('0');
  const [editActive, setEditActive] = useState(true);
  const [cfgDay, setCfgDay] = useState('10');
  const [cfgCap, setCfgCap] = useState('50');

  const employees = useMemo(() => overview?.employees || [], [overview]);
  const selected = employees.find(e => e.id === selectedId);
  const itemTotal = useMemo(() => cart.reduce((s, i) => s + i.price * i.quantity, 0), [cart]);
  const discounted = Math.round((itemTotal * (1 - Number(selected?.discount_pct || 0) / 100) + Number.EPSILON) * 100) / 100;

  const loadOverview = useCallback(async (range = {}) => {
    const params = {};
    if (range.start) params.start = range.start;
    if (range.end) params.end = range.end;
    const { data } = await api.get('/employee-credit/overview', { params });
    setOverview(data);
    setPeriod({ start: data.start, end: data.end });
    setCfgDay(String(data.settings?.settle_day ?? 10));
    setCfgCap(String(data.settings?.exception_cap ?? 50));
    return data;
  }, []);

  const loadStatement = useCallback(async (employeeId, range = {}) => {
    if (!employeeId) return;
    const params = {};
    if (range.start) params.start = range.start;
    if (range.end) params.end = range.end;
    const { data } = await api.get(`/employee-credit/employees/${encodeURIComponent(employeeId)}/statement`, { params });
    setStatement(data);
    setStPeriod({ start: data.start, end: data.end });
  }, []);

  const refresh = useCallback(async () => {
    await loadOverview(period);
    if (tab === 'extrato' && selectedId) await loadStatement(selectedId, stPeriod);
  }, [loadOverview, loadStatement, period, stPeriod, tab, selectedId]);

  useEffect(() => {
    if (!open) return;
    (async () => {
      try {
        const [data, menu] = await Promise.all([loadOverview(), api.get('/products')]);
        setProducts((Array.isArray(menu.data) ? menu.data : []).filter(p => p.is_available !== false));
        setSelectedId(prev => prev || data.employees.find(e => e.active)?.id || '');
      } catch (error) { toast.error(apiError(error).message); }
    })();
  }, [open, loadOverview]);

  useEffect(() => {
    setCart([]); setBlockInfo(null); setStatement(null);
    purchaseIdRef.current = null; settleIdRef.current = null;
    if (selected) {
      setEditLimit(String(selected.limit));
      setEditDiscount(String(selected.discount_pct || 0));
      setEditActive(selected.active);
    }
  // só quando troca o funcionário
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  useEffect(() => {
    if (open && tab === 'extrato' && selectedId && !statement) {
      loadStatement(selectedId, {}).catch(e => toast.error(apiError(e).message));
    }
  }, [open, tab, selectedId, statement, loadStatement]);

  const run = async (fn) => {
    if (busy) return;
    setBusy(true);
    try { await fn(); } catch (error) { toast.error(apiError(error).message); } finally { setBusy(false); }
  };

  // ----- Lançar -----
  const addCart = () => {
    const product = products.find(p => p.id === productId);
    if (!product) { toast.error('Escolha um produto'); return; }
    const quantity = Number(qty);
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > 30) { toast.error('Quantidade deve ser entre 1 e 30'); return; }
    setCart(old => {
      const existing = old.find(x => x.id === product.id);
      if (existing) {
        if (existing.quantity + quantity > 30) { toast.error('Máximo de 30 unidades por produto'); return old; }
        return old.map(x => (x.id === product.id ? { ...x, quantity: x.quantity + quantity } : x));
      }
      return [...old, { id: product.id, name: product.name, price: Number(product.price || 0), quantity }];
    });
    purchaseIdRef.current = null; setBlockInfo(null);
    setProductId(''); setQty(1);
  };

  const savePurchase = async (withException = false) => {
    if (busy || !selected?.active || !cart.length) return;
    const requestId = purchaseIdRef.current || newRequestId();
    purchaseIdRef.current = requestId;
    const body = {
      employee_id: selectedId, request_id: requestId,
      items: cart.map(x => ({ product_id: x.id, quantity: x.quantity })),
    };
    if (withException) {
      body.exception = { reason: exReason.trim() };
      if (!admin) { body.exception.admin_email = exEmail.trim(); body.exception.admin_password = exPassword; }
    }
    setBusy(true);
    try {
      const { data } = await api.post('/employee-credit/purchases', body);
      toast.success(withException ? 'Consumo registrado com exceção liberada' : 'Consumo registrado a prazo, fora do caixa');
      if (data.grace) toast.warning(`Aviso: ${data.grace}`);
      setCart([]); setBlockInfo(null); setExReason(''); setExPassword('');
      purchaseIdRef.current = null;
      await loadOverview(period);
    } catch (error) {
      const info = apiError(error);
      if (['limit', 'overdue', 'exception_cap'].includes(info.code)) setBlockInfo(info);
      else toast.error(info.message);
      if (info.status === 403) setExPassword('');
    } finally { setBusy(false); }
  };

  // ----- Quitação -----
  const settle = () => run(async () => {
    const value = Number(payValue);
    if (!(value > 0) || !selected) return;
    const label = { cash: 'Dinheiro', pix: 'Pix', card: 'Cartão', payroll: 'Desconto em folha' }[payMethod];
    const where = payMethod === 'payroll' ? 'Não entra no caixa.' : 'Entra no caixa aberto como recebimento de funcionário.';
    if (!window.confirm(`Registrar quitação de ${money(value)} (${label}) de ${selected.name}? ${where}`)) return;
    const requestId = settleIdRef.current || newRequestId();
    settleIdRef.current = requestId;
    const { data } = await api.post(`/employee-credit/employees/${encodeURIComponent(selectedId)}/settlements`, {
      request_id: requestId, amount: value, method: payMethod, note: payNote.trim(),
    });
    toast.success(data.message);
    settleIdRef.current = null; setPayValue(''); setPayNote('');
    await loadOverview(period);
    await loadStatement(selectedId, stPeriod);
  });

  const voidPurchase = tx => {
    const note = window.prompt(`Motivo do estorno do consumo de ${money(tx.amount)}:`, 'Correção de lançamento');
    if (!note?.trim()) return;
    run(async () => {
      await api.post(`/employee-credit/employees/${encodeURIComponent(selectedId)}/void-purchase`, {
        request_id: newRequestId(), purchase_id: tx.id, note: note.trim(),
      });
      toast.success('Consumo estornado (histórico mantido)');
      await loadOverview(period);
      await loadStatement(selectedId, stPeriod);
    });
  };

  // ----- Cadastro -----
  const createEmployee = () => run(async () => {
    await api.post('/employee-credit/employees', {
      name: staffName.trim(), monthly_limit: Number(staffLimit), discount_pct: Number(staffDiscount),
    });
    toast.success('Funcionário cadastrado');
    setStaffName('');
    await loadOverview(period);
  });

  const saveEmployee = () => run(async () => {
    await api.put(`/employee-credit/employees/${encodeURIComponent(selectedId)}`, {
      monthly_limit: Number(editLimit), discount_pct: Number(editDiscount), active: editActive,
    });
    toast.success('Limite e cadastro atualizados');
    await loadOverview(period);
  });

  const saveSettings = () => run(async () => {
    await api.put('/employee-credit/settings', { settle_day: Number(cfgDay), exception_cap: Number(cfgCap) });
    toast.success('Configuração salva');
    await loadOverview(period);
  });

  const openStatementOf = id => { setSelectedId(id); setStatement(null); setTab('extrato'); };

  const exportStatement = () => statement && downloadText(
    `extrato-${statement.employee.name.replace(/\W+/g, '-')}-${statement.start}-a-${statement.end}.csv`,
    statementCsv(statement));
  const printStatement = () => {
    if (statement && !printHtml(statementPrintHtml(statement))) toast.error('Libere as janelas pop-up para imprimir');
  };

  const employeeSelect = (
    <select className={select} value={selectedId} onChange={e => setSelectedId(e.target.value)} data-testid="employee-credit-select">
      <option value="">Selecione</option>
      {employees.filter(e => e.active || e.id === selectedId || tab !== 'lancar').map(e => (
        <option key={e.id} value={e.id}>{e.name}{e.active ? '' : ' (desativado)'}</option>
      ))}
    </select>
  );

  return (
    <Dialog open={open} onOpenChange={o => { if (!busy) onOpenChange(o); }}>
      <DialogContent className="max-w-4xl max-h-[90vh] overflow-y-auto" data-testid="employee-credit-dialog">
        <DialogHeader>
          <DialogTitle>Consumo de funcionários</DialogTitle>
          <DialogDescription>
            Consumo de funcionário não é venda: não entra em vendas, nos 10% nem no faturamento.
            {overview && ` Limite por mês do dia de operação; saldo do mês anterior deve ser quitado até o dia ${overview.settings.settle_day}.`}
          </DialogDescription>
        </DialogHeader>

        <Tabs value={tab} onValueChange={setTab}>
          <TabsList className="flex w-full flex-wrap h-auto">
            <TabsTrigger value="lancar">Lançar</TabsTrigger>
            <TabsTrigger value="geral" data-testid="employee-credit-tab-overview">Visão geral</TabsTrigger>
            <TabsTrigger value="extrato" data-testid="employee-credit-tab-statement">Extrato e quitação</TabsTrigger>
            {admin && <TabsTrigger value="cadastro">Cadastro</TabsTrigger>}
          </TabsList>

          {/* ---------- Lançar ---------- */}
          <TabsContent value="lancar" className="space-y-3">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div className="space-y-1"><Label>Funcionário</Label>{employeeSelect}</div>
              <div className="rounded-md border p-2"><StatusBox emp={selected} /></div>
            </div>
            <div className="space-y-2 rounded-lg border p-3">
              <strong>Lançar consumo a prazo</strong>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-6">
                <select className={`${select} sm:col-span-4`} value={productId} onChange={e => setProductId(e.target.value)}>
                  <option value="">Produto do cardápio...</option>
                  {products.map(p => <option key={p.id} value={p.id}>{p.name} · {money(p.price)}</option>)}
                </select>
                <Input type="number" min="1" max="30" value={qty} onChange={e => setQty(e.target.value)} />
                <Button type="button" variant="secondary" onClick={addCart} disabled={!selected?.active}>Adicionar</Button>
              </div>
              {cart.map(x => (
                <div className="flex items-center justify-between gap-2 text-sm" key={x.id}>
                  <span>{x.quantity}× {x.name}</span>
                  <span>{money(x.price * x.quantity)}
                    <button type="button" className="ml-2 text-red-600 underline"
                      onClick={() => { setCart(old => old.filter(v => v.id !== x.id)); purchaseIdRef.current = null; setBlockInfo(null); }}>
                      Remover
                    </button>
                  </span>
                </div>
              ))}
              <div className="flex justify-between font-bold">
                Total a lançar {selected?.discount_pct ? `(${selected.discount_pct}% de desconto)` : ''}<span>{money(discounted)}</span>
              </div>
              <Button type="button" className="w-full" disabled={busy || !selected?.active || !cart.length}
                onClick={() => savePurchase(false)} data-testid="employee-credit-save">
                {busy ? 'Registrando...' : 'Registrar consumo'}
              </Button>

              {blockInfo && (
                <div className="space-y-2 rounded-md border-2 border-red-400 bg-red-50 p-3" data-testid="employee-credit-block">
                  <p className="font-bold text-red-700">{blockInfo.message}</p>
                  {blockInfo.canException ? <>
                    <p className="text-sm">
                      Exceção: só com liberação de um administrador, até {money(blockInfo.detail.exception_cap)} acima
                      do limite no mês (cabe mais {money(blockInfo.detail.exception_room)}).
                    </p>
                    <Input placeholder="Motivo da exceção (obrigatório)" value={exReason} onChange={e => setExReason(e.target.value)} />
                    {!admin && (
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <Input placeholder="E-mail do administrador" autoComplete="off" value={exEmail} onChange={e => setExEmail(e.target.value)} />
                        <Input placeholder="Senha do administrador" type="password" autoComplete="new-password" value={exPassword} onChange={e => setExPassword(e.target.value)} />
                      </div>
                    )}
                    <Button type="button" variant="destructive" data-testid="employee-credit-exception"
                      disabled={busy || exReason.trim().length < 4 || (!admin && (!exEmail.trim() || !exPassword))}
                      onClick={() => savePurchase(true)}>
                      Liberar exceção e registrar
                    </Button>
                  </> : blockInfo.code === 'exception_cap' ? null : (
                    <p className="text-sm">Sem exceção possível: só aumentando o limite no cadastro.</p>
                  )}
                </div>
              )}
              <p className="text-xs text-muted-foreground">
                Este lançamento registra só a dívida do funcionário. NÃO envia à cozinha/bar e NÃO baixa estoque.
              </p>
            </div>
          </TabsContent>

          {/* ---------- Visão geral ---------- */}
          <TabsContent value="geral" className="space-y-3">
            <div className="flex flex-wrap items-end gap-2">
              <div><Label>De</Label><Input type="date" value={period.start} onChange={e => setPeriod(p => ({ ...p, start: e.target.value }))} /></div>
              <div><Label>Até</Label><Input type="date" value={period.end} onChange={e => setPeriod(p => ({ ...p, end: e.target.value }))} /></div>
              <Button type="button" disabled={busy} onClick={() => run(() => loadOverview(period))}>Consultar</Button>
              <Button type="button" variant="outline" disabled={!overview}
                onClick={() => downloadText(`consumo-funcionarios-${overview.start}-a-${overview.end}.csv`, overviewCsv(overview))}>
                Exportar CSV
              </Button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="employee-credit-overview">
                <thead><tr className="border-b text-left">
                  <th className="p-1">Funcionário</th><th className="p-1 text-right">Limite</th>
                  <th className="p-1 text-right">Usado no mês</th><th className="p-1 text-right">Disponível</th>
                  <th className="p-1 text-right">Em aberto</th><th className="p-1 text-right">Consumido no período</th>
                  <th className="p-1 text-right">Quitado no período</th><th className="p-1">Situação</th>
                </tr></thead>
                <tbody>
                  {employees.map(e => (
                    <tr key={e.id} className="cursor-pointer border-b hover:bg-muted" onClick={() => openStatementOf(e.id)}>
                      <td className="p-1 font-medium">{e.name}{e.active ? '' : ' (desativado)'}</td>
                      <td className="p-1 text-right">{money(e.limit)}</td>
                      <td className="p-1 text-right">{money(e.used)}</td>
                      <td className="p-1 text-right">{money(e.available)}</td>
                      <td className="p-1 text-right font-bold">{money(e.outstanding_total)}</td>
                      <td className="p-1 text-right">{money(e.period?.net_consumed)}</td>
                      <td className="p-1 text-right">{money(e.period?.settled_total)}</td>
                      <td className={`p-1 ${e.blocked ? 'text-red-700 font-bold' : e.grace ? 'text-amber-800' : 'text-green-700'}`}>{situation(e)}</td>
                    </tr>
                  ))}
                  {!employees.length && <tr><td className="p-2" colSpan={8}>Nenhum funcionário cadastrado.</td></tr>}
                </tbody>
              </table>
            </div>
            <p className="text-xs text-muted-foreground">Clique num funcionário para abrir o extrato.</p>
          </TabsContent>

          {/* ---------- Extrato e quitação ---------- */}
          <TabsContent value="extrato" className="space-y-3">
            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-[12rem] flex-1"><Label>Funcionário</Label>{employeeSelect}</div>
              <div><Label>De</Label><Input type="date" value={stPeriod.start} onChange={e => setStPeriod(p => ({ ...p, start: e.target.value }))} /></div>
              <div><Label>Até</Label><Input type="date" value={stPeriod.end} onChange={e => setStPeriod(p => ({ ...p, end: e.target.value }))} /></div>
              <Button type="button" disabled={busy || !selectedId} onClick={() => run(() => loadStatement(selectedId, stPeriod))}>Consultar</Button>
              <Button type="button" variant="outline" disabled={!statement} onClick={printStatement}>Imprimir</Button>
              <Button type="button" variant="outline" disabled={!statement} onClick={exportStatement}>Exportar CSV</Button>
            </div>
            {statement && <>
              <div className="rounded-md border p-2"><StatusBox emp={statement.status} /></div>
              <div className="text-sm">
                Período {brDate(statement.start)} a {brDate(statement.end)} · Saldo anterior: {money(statement.opening_balance)} ·
                Consumido: {money(statement.totals.net_consumed)} · Quitado: {money(statement.totals.settled_total)} ·
                <strong> Saldo no fim do período: {money(statement.closing_balance)}</strong>
              </div>
              <div className="max-h-72 overflow-y-auto">
                <table className="w-full text-sm" data-testid="employee-credit-statement">
                  <thead><tr className="border-b text-left">
                    <th className="p-1">Data</th><th className="p-1">Lançamento</th><th className="p-1">Por</th>
                    <th className="p-1 text-right">Valor</th><th className="p-1 text-right">Saldo</th>{admin && <th />}
                  </tr></thead>
                  <tbody>
                    {statement.transactions.map(tx => (
                      <tr key={tx.id} className="border-b align-top">
                        <td className="p-1 whitespace-nowrap">{brDate(tx.business_date)} {brTime(tx.at)}</td>
                        <td className="p-1">{describeTx(tx)}
                          {txNote(tx) && <div className={`text-xs ${tx.exception ? 'text-red-700' : 'text-muted-foreground'}`}>{txNote(tx)}</div>}
                        </td>
                        <td className="p-1">{tx.created_by}</td>
                        <td className={`p-1 text-right ${tx.delta < 0 ? 'text-green-700' : ''}`}>{money(tx.delta)}</td>
                        <td className="p-1 text-right">{money(tx.balance)}</td>
                        {admin && <td className="p-1">{tx.type === 'purchase' && (
                          <button type="button" disabled={busy} className="text-red-600 underline" onClick={() => voidPurchase(tx)}>Estornar</button>
                        )}</td>}
                      </tr>
                    ))}
                    {!statement.transactions.length && <tr><td className="p-2" colSpan={6}>Nenhum lançamento no período.</td></tr>}
                  </tbody>
                </table>
              </div>

              <div className="space-y-2 rounded-lg border p-3" data-testid="employee-credit-settle">
                <strong>Registrar quitação</strong>
                <p className="text-sm">Em aberto: <strong>{money(statement.status.outstanding_total)}</strong>. Quita os meses mais antigos primeiro; pode ser parcial.</p>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                  <div><Label>Valor (R$)</Label>
                    <Input type="number" min="0" step="0.01" value={payValue} onChange={e => { setPayValue(e.target.value); settleIdRef.current = null; }} /></div>
                  <div><Label>Forma</Label>
                    <select className={select} value={payMethod} onChange={e => { setPayMethod(e.target.value); settleIdRef.current = null; }}>
                      <option value="cash">Dinheiro</option>
                      <option value="pix">Pix</option>
                      <option value="card">Cartão</option>
                      {admin && <option value="payroll">Desconto em folha</option>}
                    </select></div>
                  <div><Label>Observação</Label>
                    <Input placeholder={payMethod === 'payroll' ? 'Ex.: folha de dezembro' : 'Opcional'} value={payNote}
                      onChange={e => { setPayNote(e.target.value); settleIdRef.current = null; }} /></div>
                </div>
                <Button type="button" data-testid="employee-credit-settle-btn"
                  disabled={busy || !(Number(payValue) > 0) || Number(payValue) > Number(statement.status.outstanding_total) + 0.001}
                  onClick={settle}>Registrar quitação</Button>
                <p className="text-xs text-muted-foreground">
                  Dinheiro, Pix e cartão exigem caixa aberto e aparecem no fechamento em "Recebimentos de funcionários", fora das vendas
                  (só o dinheiro entra na gaveta). Desconto em folha não entra no caixa{admin ? '' : ' e só o administrador registra'}.
                </p>
              </div>
            </>}
            {!statement && <p className="text-sm">Escolha um funcionário para ver o extrato.</p>}
          </TabsContent>

          {/* ---------- Cadastro (admin) ---------- */}
          {admin && (
            <TabsContent value="cadastro" className="space-y-3">
              <div className="space-y-2 rounded-lg border p-3">
                <strong>Cadastrar funcionário</strong>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                  <Input placeholder="Nome do funcionário" value={staffName} onChange={e => setStaffName(e.target.value)} />
                  <Input placeholder="Limite R$" type="number" min="0" step="0.01" value={staffLimit} onChange={e => setStaffLimit(e.target.value)} />
                  <Input placeholder="Desconto %" type="number" min="0" max="100" value={staffDiscount} onChange={e => setStaffDiscount(e.target.value)} />
                </div>
                <Button type="button" variant="outline" onClick={createEmployee} disabled={busy || staffName.trim().length < 2}>Cadastrar</Button>
              </div>
              <div className="space-y-2 rounded-lg border p-3">
                <strong>Limite e situação</strong>
                {employeeSelect}
                {selected && <>
                  <div className="grid grid-cols-2 gap-2">
                    <div><Label>Limite mensal (R$)</Label><Input type="number" min="0" step="0.01" value={editLimit} onChange={e => setEditLimit(e.target.value)} /></div>
                    <div><Label>Desconto (%)</Label><Input type="number" min="0" max="100" value={editDiscount} onChange={e => setEditDiscount(e.target.value)} /></div>
                  </div>
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={editActive} onChange={e => setEditActive(e.target.checked)} /> Crédito ativo
                  </label>
                  <Button type="button" variant="outline" disabled={busy} onClick={saveEmployee}>Salvar alterações de {selected.name}</Button>
                </>}
              </div>
              <div className="space-y-2 rounded-lg border p-3">
                <strong>Regras</strong>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <div><Label>Prazo para quitar o mês anterior (dia do mês, 1 a 28)</Label>
                    <Input type="number" min="1" max="28" value={cfgDay} onChange={e => setCfgDay(e.target.value)} /></div>
                  <div><Label>Teto da exceção acima do limite, por mês (R$)</Label>
                    <Input type="number" min="0" step="0.01" value={cfgCap} onChange={e => setCfgCap(e.target.value)} /></div>
                </div>
                <Button type="button" variant="outline" disabled={busy} onClick={saveSettings}>Salvar regras</Button>
              </div>
              <Button type="button" variant="ghost" disabled={busy} onClick={() => run(refresh)}>Atualizar dados</Button>
            </TabsContent>
          )}
        </Tabs>
      </DialogContent>
    </Dialog>
  );
}
