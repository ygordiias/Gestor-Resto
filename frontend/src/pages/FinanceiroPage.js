import React, { useCallback, useEffect, useMemo, useState } from 'react';
import Layout from '../components/Layout';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Input } from '../components/ui/input';
import { Button } from '../components/ui/button';
import { Badge } from '../components/ui/badge';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs';
import api, { financeAPI } from '../lib/api';
import { formatCurrency, cn } from '../lib/utils';
import { toast } from 'sonner';
import { Loader2, Paperclip, RefreshCw, CheckCircle2, AlertTriangle } from 'lucide-react';
import {
  ResponsiveContainer, ComposedChart, Line, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ReferenceLine,
} from 'recharts';

const CATEGORIES = [
  ['insumos', 'Insumos'], ['energia', 'Energia'], ['agua', 'Água'], ['gas', 'Gás'], ['aluguel', 'Aluguel'],
  ['internet', 'Internet'], ['folha', 'Folha'], ['extras_freelancer', 'Extras/freelancer'],
  ['taxas_plataforma', 'Taxas de plataforma'], ['impostos', 'Impostos'], ['manutencao', 'Manutenção'],
  ['outros', 'Outros'],
];
const CATEGORY_LABEL = Object.fromEntries(CATEGORIES);
const ORIGIN_LABEL = { ifood: 'iFood', '99food': '99', mercado_pago: 'Mercado Pago', outros: 'Outros' };
const CHANNEL_LABEL = {
  salao: 'Salão', balcao: 'Balcão', site_whatsapp: 'Site/WhatsApp', ifood: 'iFood', '99food': '99', outros: 'Outros',
};
const PAY_METHODS = ['pix', 'dinheiro', 'boleto', 'cartao', 'transferencia', 'debito_automatico'];

const selectClass = 'flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm';

function localISO(d = new Date()) {
  const off = d.getTimezoneOffset();
  return new Date(d.getTime() - off * 60000).toISOString().slice(0, 10);
}
function addDays(iso, n) {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + n);
  return localISO(d);
}
function brDate(iso) {
  return iso ? iso.split('-').reverse().join('/') : '—';
}
function apiError(err, fallback) {
  const detail = err?.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg;
  return fallback;
}

// ------------------------------------------------------------------ lançamento rápido
function QuickExpense({ onSaved }) {
  const empty = {
    descricao: '', categoria: 'insumos', fornecedor: '', valor: '', data_vencimento: localISO(),
    pago: false, forma_pagamento: 'pix', numero_nota: '', observacao: '', recorrente: '', dia: '',
  };
  const [f, setF] = useState(empty);
  const [file, setFile] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    const valor = parseFloat(String(f.valor).replace(',', '.'));
    if (!f.descricao.trim() || !(valor > 0)) {
      toast.error('Informe descrição e valor');
      return;
    }
    const body = {
      descricao: f.descricao.trim(), categoria: f.categoria, fornecedor: f.fornecedor || null, valor,
      data_vencimento: f.data_vencimento, forma_pagamento: f.forma_pagamento || null,
      numero_nota: f.numero_nota || null, observacao: f.observacao || null,
      data_pagamento: f.pago && !f.recorrente ? f.data_vencimento : null,
    };
    if (f.recorrente) {
      body.recorrente = { frequencia: f.recorrente, dia: parseInt(f.dia || (f.recorrente === 'mensal' ? 1 : 0), 10) };
    }
    setSaving(true);
    try {
      const { data } = await financeAPI.createExpense(body);
      if (file) {
        try {
          await financeAPI.uploadReceipt(data.id, file);
        } catch (err) {
          toast.error(apiError(err, 'Despesa salva, mas o comprovante não foi enviado'));
        }
      }
      toast.success(f.recorrente ? 'Recorrência salva (gere o mês na aba Folha)' : 'Despesa lançada');
      setF({ ...empty, categoria: f.categoria });
      setFile(null);
      onSaved?.();
    } catch (err) {
      toast.error(apiError(err, 'Erro ao lançar despesa'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card>
      <CardHeader className="pb-2"><CardTitle className="text-lg">Lançar despesa</CardTitle></CardHeader>
      <CardContent>
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
          <Input placeholder="Descrição *" value={f.descricao} onChange={set('descricao')} className="sm:col-span-2" />
          <Input placeholder="Valor (R$) *" inputMode="decimal" value={f.valor} onChange={set('valor')}
                 className="text-lg font-semibold" />
          <select className={selectClass} value={f.categoria} onChange={set('categoria')}>
            {CATEGORIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          <Input placeholder="Fornecedor" value={f.fornecedor} onChange={set('fornecedor')} />
          <Input placeholder="Nº da nota do fornecedor" value={f.numero_nota} onChange={set('numero_nota')} />
          <label className="text-xs text-muted-foreground">
            Vencimento
            <Input type="date" value={f.data_vencimento} onChange={set('data_vencimento')} />
          </label>
          <label className="text-xs text-muted-foreground">
            Forma de pagamento
            <select className={selectClass} value={f.forma_pagamento} onChange={set('forma_pagamento')}>
              {PAY_METHODS.map((m) => <option key={m} value={m}>{m}</option>)}
            </select>
          </label>
          <label className="text-xs text-muted-foreground">
            Recorrência
            <select className={selectClass} value={f.recorrente} onChange={set('recorrente')}>
              <option value="">Não repete</option>
              <option value="mensal">Mensal</option>
              <option value="semanal">Semanal</option>
            </select>
          </label>
          {f.recorrente && (
            <label className="text-xs text-muted-foreground">
              {f.recorrente === 'mensal' ? 'Dia do mês (1-31)' : 'Dia da semana'}
              {f.recorrente === 'mensal' ? (
                <Input type="number" min={1} max={31} value={f.dia} onChange={set('dia')} />
              ) : (
                <select className={selectClass} value={f.dia} onChange={set('dia')}>
                  {['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo'].map((d, i) => (
                    <option key={d} value={i}>{d}</option>
                  ))}
                </select>
              )}
            </label>
          )}
          <Input placeholder="Observação" value={f.observacao} onChange={set('observacao')} className="sm:col-span-2" />
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={f.pago} onChange={set('pago')} disabled={!!f.recorrente} />
            Já paga (na data do vencimento)
          </label>
          <label className="flex items-center gap-2 text-sm cursor-pointer">
            <Paperclip className="w-4 h-4" />
            <span className="truncate">{file ? file.name : 'Comprovante (foto ou PDF, até 6 MB)'}</span>
            <input type="file" accept="image/jpeg,image/png,image/webp,application/pdf" capture="environment"
                   className="hidden" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          </label>
          <Button type="submit" disabled={saving} className="sm:col-span-2 h-12 text-base">
            {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Salvar despesa'}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

// ------------------------------------------------------------------ contas a vencer
function DueBills({ refreshKey, onChanged }) {
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [ate, setAte] = useState(addDays(localISO(), 30));

  const load = useCallback(() => {
    setLoading(true);
    financeAPI.listExpenses({ status: 'em_aberto', vencimento_ate: ate, limit: 200 })
      .then(({ data }) => { setRows(data.items); setTotal(data.total); })
      .catch((err) => toast.error(apiError(err, 'Erro ao carregar contas')))
      .finally(() => setLoading(false));
  }, [ate]);
  useEffect(load, [load, refreshKey]);

  const today = localISO();
  const sum = rows.reduce((s, r) => s + r.valor, 0);

  const pay = async (r) => {
    try {
      await financeAPI.payExpense(r.id, { data_pagamento: today });
      toast.success('Marcada como paga');
      load();
      onChanged?.();
    } catch (err) {
      toast.error(apiError(err, 'Erro ao pagar'));
    }
  };
  const attach = async (r, file) => {
    if (!file) return;
    try {
      await financeAPI.uploadReceipt(r.id, file);
      toast.success('Comprovante anexado');
      load();
    } catch (err) {
      toast.error(apiError(err, 'Erro ao enviar comprovante'));
    }
  };
  const openReceipt = async (r, c) => {
    try {
      const res = await api.get(financeAPI.receiptUrl(r.id, c.id), { responseType: 'blob' });
      window.open(URL.createObjectURL(res.data), '_blank', 'noopener');
    } catch {
      toast.error('Não foi possível abrir o comprovante');
    }
  };

  return (
    <Card>
      <CardHeader className="pb-2 flex flex-row items-center justify-between gap-2">
        <CardTitle className="text-lg">Contas a vencer</CardTitle>
        <label className="text-xs text-muted-foreground flex items-center gap-2">
          até <Input type="date" value={ate} onChange={(e) => setAte(e.target.value)} className="h-8 w-36" />
        </label>
      </CardHeader>
      <CardContent className="space-y-2">
        <p className="text-sm text-muted-foreground">
          {total} conta(s) · {formatCurrency(sum)}
          {total > rows.length && ` (mostrando ${rows.length})`}
        </p>
        {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nenhuma conta em aberto no período.</p>
        ) : rows.map((r) => {
          const late = r.data_vencimento < today;
          return (
            <div key={r.id} className={cn('rounded-md border p-3 flex flex-col gap-2 sm:flex-row sm:items-center',
              late && 'border-destructive/60')}>
              <div className="flex-1 min-w-0">
                <div className="font-medium truncate">{r.descricao}</div>
                <div className="text-xs text-muted-foreground">
                  {CATEGORY_LABEL[r.categoria] || r.categoria}{r.fornecedor ? ` · ${r.fornecedor}` : ''}
                  {r.numero_nota ? ` · NF ${r.numero_nota}` : ''}
                </div>
                {r.comprovantes?.length > 0 && (
                  <div className="flex gap-2 mt-1 flex-wrap">
                    {r.comprovantes.map((c, i) => (
                      <button key={c.id} type="button" className="text-xs underline" onClick={() => openReceipt(r, c)}>
                        comprovante {i + 1}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <div className="flex items-center gap-2 justify-between sm:justify-end">
                <div className="text-right">
                  <div className="font-semibold">{formatCurrency(r.valor)}</div>
                  <div className={cn('text-xs', late ? 'text-destructive' : 'text-muted-foreground')}>
                    {late ? 'venceu ' : 'vence '}{brDate(r.data_vencimento)}
                  </div>
                </div>
                <label className="cursor-pointer p-2" title="Anexar comprovante">
                  <Paperclip className="w-4 h-4" />
                  <input type="file" accept="image/jpeg,image/png,image/webp,application/pdf" className="hidden"
                         onChange={(e) => attach(r, e.target.files?.[0])} />
                </label>
                <Button size="sm" onClick={() => pay(r)}>Pagar</Button>
              </div>
            </div>
          );
        })}
      </CardContent>
    </Card>
  );
}

// ------------------------------------------------------------------ folha do mês
function Payroll({ onChanged }) {
  const [mes, setMes] = useState(localISO().slice(0, 7));
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ nome: '', tipo: 'mensal', valor: '', dias: '5', vale: '', dia_vale: '20',
    dias_semana: [], employee_credit_id: '' });
  const [creditEmployees, setCreditEmployees] = useState([]);

  const load = useCallback(() => {
    setLoading(true);
    financeAPI.getPayroll(mes)
      .then(({ data: d }) => setData(d))
      .catch((err) => toast.error(apiError(err, 'Erro ao carregar folha')))
      .finally(() => setLoading(false));
  }, [mes]);
  useEffect(load, [load]);
  useEffect(() => {
    api.get('/employee-credit/employees').then(({ data: d }) => setCreditEmployees(d?.employees || d || []))
      .catch(() => setCreditEmployees([]));
  }, []);

  const generate = async () => {
    setBusy(true);
    try {
      const { data: d } = await financeAPI.generateMonth(mes);
      toast.success(`Gerado: ${d.criados.folha} de folha, ${d.criados.recorrentes} recorrentes, `
        + `${d.recebiveis_criados} recebíveis`);
      load();
      onChanged?.();
    } catch (err) {
      toast.error(apiError(err, 'Erro ao gerar o mês'));
    } finally {
      setBusy(false);
    }
  };

  const addProfile = async (e) => {
    e.preventDefault();
    const body = {
      nome: form.nome.trim(), tipo: form.tipo, valor: parseFloat(String(form.valor).replace(',', '.')),
      dias_pagamento: form.dias.split(/[,\s]+/).filter(Boolean).map(Number),
      dias_semana: form.dias_semana, vale: parseFloat(String(form.vale || 0).replace(',', '.')) || 0,
      dia_vale: form.vale ? parseInt(form.dia_vale, 10) : null,
      employee_credit_id: form.employee_credit_id || null,
    };
    try {
      await financeAPI.createProfile(body);
      toast.success('Funcionário adicionado à folha');
      setForm({ ...form, nome: '', valor: '', vale: '' });
      load();
    } catch (err) {
      toast.error(apiError(err, 'Erro ao salvar'));
    }
  };

  const toggleWeekday = (i) => setForm({
    ...form,
    dias_semana: form.dias_semana.includes(i) ? form.dias_semana.filter((x) => x !== i) : [...form.dias_semana, i],
  });

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="pb-2 flex flex-row items-center justify-between gap-2 flex-wrap">
          <CardTitle className="text-lg">Folha do mês</CardTitle>
          <div className="flex gap-2 items-center">
            <Input type="month" value={mes} onChange={(e) => setMes(e.target.value)} className="h-9 w-40" />
            <Button size="sm" onClick={generate} disabled={busy}>
              {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Gerar mês'}
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-2">
          <p className="text-xs text-muted-foreground">
            "Gerar mês" cria folha e despesas recorrentes do mês; rodar de novo não duplica.
            O abatimento do crédito de funcionário é só sugestão: nada é descontado automaticamente.
          </p>
          {loading || !data ? <Loader2 className="w-5 h-5 animate-spin" /> : (
            <>
              <div className="text-sm">
                Total: <b>{formatCurrency(data.total_mes)}</b> · Abatimento sugerido:{' '}
                <b>{formatCurrency(data.total_abatimento_sugerido)}</b>
              </div>
              {data.funcionarios.map((f) => (
                <div key={f.perfil.id} className="rounded-md border p-3">
                  <div className="flex justify-between gap-2">
                    <div>
                      <div className="font-medium">{f.perfil.nome}</div>
                      <div className="text-xs text-muted-foreground">
                        {f.perfil.tipo} · {formatCurrency(f.perfil.valor)}{f.perfil.ativo ? '' : ' · inativo'}
                      </div>
                    </div>
                    <div className="text-right text-sm">
                      <div>{formatCurrency(f.total_mes)}</div>
                      {f.em_aberto > 0 && <div className="text-xs text-amber-500">em aberto {formatCurrency(f.em_aberto)}</div>}
                      {f.abatimento_credito_sugerido > 0 && (
                        <div className="text-xs text-muted-foreground">
                          crédito a abater: {formatCurrency(f.abatimento_credito_sugerido)}
                        </div>
                      )}
                    </div>
                  </div>
                  {f.lancamentos.length > 0 && (
                    <div className="mt-2 text-xs text-muted-foreground flex flex-wrap gap-x-3">
                      {f.lancamentos.map((l) => (
                        <span key={l.id}>{brDate(l.data_vencimento)} {formatCurrency(l.valor)} ({l.status.replace('_', ' ')})</span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-base">Adicionar funcionário à folha</CardTitle></CardHeader>
        <CardContent>
          <form onSubmit={addProfile} className="grid gap-3 sm:grid-cols-2">
            <Input placeholder="Nome *" value={form.nome} onChange={(e) => setForm({ ...form, nome: e.target.value })} />
            <select className={selectClass} value={form.tipo} onChange={(e) => setForm({ ...form, tipo: e.target.value })}>
              <option value="mensal">Mensal</option>
              <option value="quinzenal">Quinzenal (valor por pagamento)</option>
              <option value="diaria">Diária / extra (valor por dia)</option>
            </select>
            <Input placeholder="Valor (R$) *" inputMode="decimal" value={form.valor}
                   onChange={(e) => setForm({ ...form, valor: e.target.value })} />
            {form.tipo === 'diaria' ? (
              <div className="flex flex-wrap gap-1">
                {['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'].map((d, i) => (
                  <Button key={d} type="button" size="sm" variant={form.dias_semana.includes(i) ? 'default' : 'outline'}
                          onClick={() => toggleWeekday(i)}>{d}</Button>
                ))}
              </div>
            ) : (
              <Input placeholder="Dia(s) de pagamento (ex.: 5 ou 5,20)" value={form.dias}
                     onChange={(e) => setForm({ ...form, dias: e.target.value })} />
            )}
            {form.tipo !== 'diaria' && (
              <>
                <Input placeholder="Vale (R$, opcional)" inputMode="decimal" value={form.vale}
                       onChange={(e) => setForm({ ...form, vale: e.target.value })} />
                <Input placeholder="Dia do vale" type="number" min={1} max={31} value={form.dia_vale}
                       onChange={(e) => setForm({ ...form, dia_vale: e.target.value })} />
              </>
            )}
            <select className={selectClass} value={form.employee_credit_id}
                    onChange={(e) => setForm({ ...form, employee_credit_id: e.target.value })}>
              <option value="">Sem vínculo com o crédito de funcionário</option>
              {creditEmployees.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
            <Button type="submit">Adicionar</Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ recebíveis
function Receivables({ onChanged }) {
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [values, setValues] = useState({});
  const [settings, setSettings] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    financeAPI.listReceivables({ status: 'previsto', limit: 200 })
      .then(({ data }) => { setRows(data.items); setTotal(data.total); })
      .catch((err) => toast.error(apiError(err, 'Erro ao carregar recebíveis')))
      .finally(() => setLoading(false));
  }, []);
  useEffect(load, [load]);
  useEffect(() => { financeAPI.getSettings().then(({ data }) => setSettings(data)).catch(() => {}); }, []);

  const sync = async () => {
    try {
      const { data } = await financeAPI.syncReceivables();
      toast.success(`${data.criados} recebível(is) novo(s)`);
      load();
    } catch (err) {
      toast.error(apiError(err, 'Erro ao sincronizar'));
    }
  };
  const receive = async (r) => {
    const raw = values[r.id] ?? String(r.valor_liquido_estimado ?? r.valor);
    const v = parseFloat(String(raw).replace(',', '.'));
    if (!(v >= 0)) { toast.error('Valor inválido'); return; }
    try {
      await financeAPI.receive(r.id, { valor_recebido: v, data_recebida: localISO() });
      toast.success('Recebimento registrado (valor real substitui a estimativa)');
      load();
      onChanged?.();
    } catch (err) {
      toast.error(apiError(err, 'Erro ao dar baixa'));
    }
  };
  const saveSettings = async () => {
    try {
      const { data } = await financeAPI.saveSettings(settings);
      setSettings(data);
      toast.success('Taxas salvas');
    } catch (err) {
      toast.error(apiError(err, 'Erro ao salvar taxas'));
    }
  };

  const sum = rows.reduce((s, r) => s + (r.valor_liquido_estimado ?? r.valor), 0);
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="pb-2 flex flex-row items-center justify-between">
          <CardTitle className="text-lg">Recebíveis previstos</CardTitle>
          <Button size="sm" variant="outline" onClick={sync}><RefreshCw className="w-4 h-4 mr-1" />Sincronizar</Button>
        </CardHeader>
        <CardContent className="space-y-2">
          <p className="text-sm text-muted-foreground">
            {total} previsto(s) · líquido estimado {formatCurrency(sum)}
            {total > rows.length && ` (mostrando ${rows.length})`}
          </p>
          {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : rows.map((r) => (
            <div key={r.id} className="rounded-md border p-3 flex flex-col gap-2 sm:flex-row sm:items-center">
              <div className="flex-1">
                <div className="font-medium">
                  {ORIGIN_LABEL[r.origem] || r.origem} · {formatCurrency(r.valor)}
                </div>
                <div className="text-xs text-muted-foreground">
                  previsto {brDate(r.data_prevista)} · líquido estimado {formatCurrency(r.valor_liquido_estimado ?? r.valor)}
                  {r.data_venda ? ` · venda ${brDate(r.data_venda)}` : ''}
                </div>
              </div>
              <div className="flex gap-2 items-center">
                <Input className="h-9 w-28" inputMode="decimal" placeholder="valor real"
                       value={values[r.id] ?? ''} onChange={(e) => setValues({ ...values, [r.id]: e.target.value })} />
                <Button size="sm" onClick={() => receive(r)}><CheckCircle2 className="w-4 h-4 mr-1" />Recebido</Button>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>
      {settings && (
        <Card>
          <CardHeader className="pb-2"><CardTitle className="text-base">Taxas e prazos das plataformas</CardTitle></CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-2">
            {['ifood', '99food'].map((p) => (
              <label key={p} className="text-xs text-muted-foreground">
                Taxa estimada {ORIGIN_LABEL[p]} (%)
                <Input inputMode="decimal" value={settings.taxa_plataforma_pct[p]}
                       onChange={(e) => setSettings({ ...settings,
                         taxa_plataforma_pct: { ...settings.taxa_plataforma_pct, [p]: e.target.value } })} />
              </label>
            ))}
            {Object.keys(settings.prazo_repasse_dias).map((o) => (
              <label key={o} className="text-xs text-muted-foreground">
                Prazo de repasse {ORIGIN_LABEL[o] || o} (dias)
                <Input type="number" min={0} max={120} value={settings.prazo_repasse_dias[o]}
                       onChange={(e) => setSettings({ ...settings,
                         prazo_repasse_dias: { ...settings.prazo_repasse_dias, [o]: e.target.value } })} />
              </label>
            ))}
            <label className="text-xs text-muted-foreground">
              Dia do repasse semanal do 10% à equipe
              <select className={selectClass} value={settings.repasse_10_dia_semana}
                      onChange={(e) => setSettings({ ...settings, repasse_10_dia_semana: Number(e.target.value) })}>
                {['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo'].map((d, i) => (
                  <option key={d} value={i}>{d}</option>
                ))}
              </select>
            </label>
            <Button onClick={() => saveSettings()} className="sm:col-span-2">Salvar taxas</Button>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ projeção + resumo
function Projection({ refreshKey }) {
  const [ate, setAte] = useState(addDays(localISO(), 30));
  const [proj, setProj] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [saldo, setSaldo] = useState('');
  const [summary, setSummary] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    setError('');
    financeAPI.report('cash_projection', { ate })
      .then(({ data }) => setProj(data))
      .catch((err) => { setProj(null); setError(apiError(err, 'Erro ao projetar')); })
      .finally(() => setLoading(false));
  }, [ate]);
  useEffect(load, [load, refreshKey]);
  useEffect(() => {
    const fim = localISO();
    financeAPI.report('sales_summary', { inicio: `${fim.slice(0, 7)}-01`, fim })
      .then(({ data }) => setSummary(data)).catch(() => setSummary(null));
  }, [refreshKey]);

  const addSnapshot = async (e) => {
    e.preventDefault();
    const v = parseFloat(String(saldo).replace(',', '.'));
    if (Number.isNaN(v)) { toast.error('Saldo inválido'); return; }
    try {
      await financeAPI.addSnapshot({ saldo: v });
      toast.success('Saldo registrado');
      setSaldo('');
      load();
    } catch (err) {
      toast.error(apiError(err, 'Erro ao salvar saldo'));
    }
  };

  const chart = useMemo(() => (proj?.serie || []).map((d) => ({
    ...d,
    dia: brDate(d.data).slice(0, 5),
    entradas: d.vendas_previstas + d.entrega_prevista + d.taxa_servico_prevista + d.recebiveis,
    saidas_neg: -(d.saidas + d.repasse_10),
  })), [proj]);

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-lg">Projeção de caixa</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          <form onSubmit={addSnapshot} className="flex gap-2 flex-wrap items-end">
            <label className="text-xs text-muted-foreground">
              Saldo atual (conta + caixa)
              <Input inputMode="decimal" placeholder="R$" value={saldo} onChange={(e) => setSaldo(e.target.value)}
                     className="w-40" />
            </label>
            <Button type="submit" variant="outline">Informar saldo</Button>
            <label className="text-xs text-muted-foreground ml-auto">
              Projetar até
              <Input type="date" value={ate} onChange={(e) => setAte(e.target.value)} className="w-40" />
            </label>
          </form>
          {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : error ? (
            <p className="text-sm text-muted-foreground">{error}</p>
          ) : proj && (
            <>
              <div className="flex flex-wrap gap-2 text-sm">
                <Badge variant="outline">Saldo informado {formatCurrency(proj.snapshot.saldo)} em{' '}
                  {new Date(proj.snapshot.informado_em).toLocaleString('pt-BR')}</Badge>
                <Badge variant="outline">Saldo final {formatCurrency(proj.saldo_final)}</Badge>
                {proj.primeiro_dia_negativo ? (
                  <Badge className="bg-destructive/15 text-destructive border-destructive/40">
                    <AlertTriangle className="w-3 h-3 mr-1" />Fica negativo em {brDate(proj.primeiro_dia_negativo)}
                  </Badge>
                ) : <Badge className="bg-emerald-500/15 text-emerald-600 border-emerald-500/40">Não fica negativo</Badge>}
                {proj.repasses_10?.length > 0 && (
                  <Badge variant="outline">Repasses do 10%: {proj.repasses_10.map((p) => (
                    `${brDate(p.data).slice(0, 5)} ${formatCurrency(p.valor)}`)).join(' · ')}</Badge>
                )}
                {proj.aviso_snapshot_antigo && (
                  <Badge className="bg-amber-400/15 text-amber-600 border-amber-400/40">Saldo informado há mais de 3 dias</Badge>
                )}
              </div>
              <div className="h-72 w-full">
                <ResponsiveContainer>
                  <ComposedChart data={chart} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
                    <XAxis dataKey="dia" fontSize={11} />
                    <YAxis fontSize={11} width={60} tickFormatter={(v) => `${Math.round(v / 1000)}k`} />
                    <Tooltip formatter={(v, n) => [formatCurrency(Math.abs(v)), n]} />
                    <ReferenceLine y={0} stroke="#dc2626" />
                    {proj.primeiro_dia_negativo && (
                      <ReferenceLine x={brDate(proj.primeiro_dia_negativo).slice(0, 5)} stroke="#dc2626" strokeDasharray="4 2" />
                    )}
                    <Bar dataKey="entradas" name="Entradas" fill="#16a34a" opacity={0.5} />
                    <Bar dataKey="saidas_neg" name="Saídas" fill="#dc2626" opacity={0.5} />
                    <Line type="monotone" dataKey="saldo" name="Saldo" stroke="#2563eb" strokeWidth={2} dot={false} />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
              <p className="text-xs text-muted-foreground">{proj.nota}</p>
            </>
          )}
        </CardContent>
      </Card>

      {summary && (
        <Card>
          <CardHeader className="pb-2"><CardTitle className="text-base">Vendas do mês por canal</CardTitle></CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-xs text-muted-foreground">
                <tr className="text-left">
                  <th className="py-1">Canal</th><th>Pedidos</th><th>Bruto</th><th>10%</th><th>Entrega</th>
                  <th>Taxa plat.</th><th>Líquida</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(summary.por_canal).filter(([, r]) => r.pedidos > 0).map(([c, r]) => (
                  <tr key={c} className="border-t">
                    <td className="py-1">{CHANNEL_LABEL[c] || c}</td><td>{r.pedidos}</td>
                    <td>{formatCurrency(r.venda_bruta)}</td><td>{formatCurrency(r.taxa_servico)}</td>
                    <td>{formatCurrency(r.taxa_entrega)}</td>
                    <td>{formatCurrency(r.taxa_plataforma)}{r.taxa_plataforma_status && (
                      <span className="text-xs text-muted-foreground"> ({r.taxa_plataforma_status})</span>)}</td>
                    <td className="font-medium">{formatCurrency(r.receita_liquida)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="text-xs text-muted-foreground mt-2 space-y-1">
              <div>
                Cortesia/permuta (comandas): {summary.cortesia_permuta_comandas.pedidos} ·{' '}
                {formatCurrency(summary.cortesia_permuta_comandas.valor)} · Cortesia em itens:{' '}
                {formatCurrency(summary.total.cortesia_itens)} · Descontos: {formatCurrency(summary.total.desconto)} ·
                Promoções: {formatCurrency(summary.total.promocao)} (fora do faturamento)
              </div>
              <div>
                Entregas: {Object.entries(summary.entregas.por_canal).map(([c, d]) => (
                  `${CHANNEL_LABEL[c]} ${d.entregas} × média ${formatCurrency(d.taxa_media)}`)).join(' · ')}
                {' '}— total {formatCurrency(summary.entregas.total.taxa_entrega)}
              </div>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export default function FinanceiroPage() {
  const [refreshKey, setRefreshKey] = useState(0);
  const bump = () => setRefreshKey((k) => k + 1);
  return (
    <Layout title="Financeiro">
      <div className="p-3 sm:p-6 max-w-5xl mx-auto">
        <Tabs defaultValue="lancar">
          <TabsList className="w-full overflow-x-auto justify-start flex-nowrap">
            <TabsTrigger value="lancar">Lançar</TabsTrigger>
            <TabsTrigger value="contas">A vencer</TabsTrigger>
            <TabsTrigger value="folha">Folha</TabsTrigger>
            <TabsTrigger value="recebiveis">Recebíveis</TabsTrigger>
            <TabsTrigger value="projecao">Projeção</TabsTrigger>
          </TabsList>
          <TabsContent value="lancar" className="space-y-4">
            <QuickExpense onSaved={bump} />
            <DueBills refreshKey={refreshKey} onChanged={bump} />
          </TabsContent>
          <TabsContent value="contas"><DueBills refreshKey={refreshKey} onChanged={bump} /></TabsContent>
          <TabsContent value="folha"><Payroll onChanged={bump} /></TabsContent>
          <TabsContent value="recebiveis"><Receivables onChanged={bump} /></TabsContent>
          <TabsContent value="projecao"><Projection refreshKey={refreshKey} /></TabsContent>
        </Tabs>
      </div>
    </Layout>
  );
}
