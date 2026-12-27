// Relatórios › Consumo de funcionários (só admin; o servidor também confere o perfil).
// Os números vêm prontos de GET /employee-credit/report; a planilha, de /employee-credit/report.xlsx.
import React, { useEffect, useState } from 'react';
import { Download, Search, Users } from 'lucide-react';
import { toast } from 'sonner';
import api from '../lib/api';
import { useAuth } from '../contexts/AuthContext';
import { tem } from '../lib/permissoes';
import { apiError, brDate, brTime, money, realDay } from '../lib/employeeCredit';

const PAGE = 100;
const VIEWS = [['rows', 'Detalhado'], ['by_employee', 'Por funcionário'], ['by_item', 'Por item']];
const field = 'mt-1 w-full min-h-11 border rounded p-2 bg-background';

const PERCENT = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 });
const percent = (v) => `${PERCENT.format(Number(v || 0))}%`;

function Table({ head, children, testId }) {
  return (
    <div className="overflow-x-auto rounded border" data-testid={testId}>
      <table className="w-full whitespace-nowrap text-sm">
        <thead className="bg-muted/50">
          <tr>{head.map(([label, right]) => <th key={label} className={`whitespace-normal p-2 align-bottom font-semibold ${right ? 'text-right' : 'text-left'}`}>{label}</th>)}</tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

function Details({ rows }) {
  const [shown, setShown] = useState(PAGE);
  return (
    <>
      <Table testId="consumption-rows" head={[['Data e hora'], ['Funcionário'], ['Item'], ['Qtd.', 1], ['Valor unit.', 1],
        ['Desconto %', 1], ['Total', 1], ['Quem lançou'], ['Lançamento']]}>
        {rows.slice(0, shown).map((r, i) => (
          <tr key={i} className={`border-t ${r.voided ? 'text-muted-foreground' : ''}`}>
            <td className="p-2">
              {brDate(realDay(r.at))} {brTime(r.at)}
              {realDay(r.at) !== r.business_date && <span className="block text-xs text-muted-foreground">conta no dia {brDate(r.business_date)}</span>}
            </td>
            <td className="p-2">{r.employee}</td>
            <td className="p-2">
              <span className={r.voided ? 'line-through' : ''}>{r.item}</span>
              {r.voided && (
                <span className="block max-w-[11rem] whitespace-normal text-xs">
                  <strong className="rounded bg-red-100 px-1 text-red-800">Estornado</strong>
                  {r.voided_by && ` por ${r.voided_by}`}{r.void_note && `: ${r.void_note}`}
                </span>
              )}
            </td>
            <td className="p-2 text-right">{r.quantity ?? '—'}</td>
            <td className="p-2 text-right">{r.unit_price == null ? '—' : money(r.unit_price)}</td>
            <td className="p-2 text-right">{percent(r.discount_pct)}</td>
            <td className={`p-2 text-right font-semibold ${r.voided ? 'line-through' : ''}`}>{money(r.total)}</td>
            <td className="p-2">{r.created_by}</td>
            <td className="p-2 font-mono">{r.launch}</td>
          </tr>
        ))}
      </Table>
      {rows.length > shown && (
        <button type="button" className="min-h-11 w-full rounded border px-3 py-2 text-sm" onClick={() => setShown(shown + PAGE)}>
          Mostrar mais ({rows.length - shown} linhas)
        </button>
      )}
    </>
  );
}

export default function EmployeeConsumptionReport() {
  const [employees, setEmployees] = useState([]);
  const [filters, setFilters] = useState({ start: '', end: '', employee_id: '' });
  const [report, setReport] = useState(null);
  const [view, setView] = useState('rows');
  // Exportar (.xlsx) é do superadmin (PR 3, P1); o servidor também recusa.
  const { user } = useAuth();
  const podeExportar = tem(user, 'exportar');
  const [busy, setBusy] = useState(''); // '' | 'query' | 'export'

  // Funcionários e período padrão (mês do dia de operação até hoje).
  useEffect(() => {
    let alive = true;
    api.get('/employee-credit/overview').then(({ data }) => {
      if (!alive) return;
      setEmployees(data.employees || []);
      setFilters((f) => ({ ...f, start: f.start || data.start, end: f.end || data.end }));
    }).catch((e) => alive && toast.error(apiError(e).message));
    return () => { alive = false; };
  }, []);

  const set = (key) => (e) => setFilters({ ...filters, [key]: e.target.value });

  const query = async (event) => {
    event.preventDefault();
    if (!filters.start || !filters.end || filters.start > filters.end) {
      toast.error('Informe um período válido');
      return;
    }
    setBusy('query');
    try {
      const params = { start: filters.start, end: filters.end, ...(filters.employee_id ? { employee_id: filters.employee_id } : {}) };
      const { data } = await api.get('/employee-credit/report', { params, timeout: 30000 });
      setReport({ ...data, params, key: Date.now() });
    } catch (e) {
      toast.error(apiError(e).message);
    } finally {
      setBusy('');
    }
  };

  // Exporta o que está na tela (os filtros da última consulta), não o que foi mexido depois.
  const download = async () => {
    setBusy('export');
    try {
      const { data } = await api.get('/employee-credit/report.xlsx', { params: report.params, responseType: 'blob', timeout: 60000 });
      const url = URL.createObjectURL(data);
      const a = document.createElement('a');
      a.href = url;
      a.download = `consumo-funcionarios-${report.start}-a-${report.end}.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      toast.error('Não foi possível gerar a planilha. Tente de novo.');
    } finally {
      setBusy('');
    }
  };

  const totals = report?.totals;
  return (
    <section className="space-y-4 rounded-xl border bg-card p-4 sm:p-5" data-testid="employee-consumption-report">
      <div className="flex items-start gap-2">
        <Users className="h-6 w-6 shrink-0 text-primary" />
        <div>
          <h2 className="font-heading text-xl font-bold">Consumo de funcionários</h2>
          <p className="text-sm text-muted-foreground">
            O dia vira às 05:00: um consumo à 01:00 conta no dia anterior. Estornos aparecem marcados e ficam fora dos totais.
          </p>
        </div>
      </div>

      <form onSubmit={query} className="grid grid-cols-2 gap-3 lg:grid-cols-4 lg:items-end">
        <label className="text-sm">De<input type="date" required className={field} value={filters.start} onChange={set('start')} /></label>
        <label className="text-sm">Até<input type="date" required className={field} value={filters.end} onChange={set('end')} /></label>
        <label className="col-span-2 text-sm lg:col-span-1">Funcionário
          <select className={field} value={filters.employee_id} onChange={set('employee_id')}>
            <option value="">Todos</option>
            {employees.map((e) => <option key={e.id} value={e.id}>{e.name}{e.active ? '' : ' (inativo)'}</option>)}
          </select>
        </label>
        <button type="submit" disabled={!!busy} className="col-span-2 flex min-h-11 items-center justify-center gap-2 rounded bg-primary px-4 py-2 text-primary-foreground lg:col-span-1">
          <Search className="h-4 w-4" /> {busy === 'query' ? 'Consultando...' : 'Consultar'}
        </button>
      </form>

      {report && (
        <div className="space-y-4" key={report.key}>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="consumption-totals">
            {[['Consumido no período', totals.consumed], ['Pago/descontado no período', totals.paid],
              [`Saldo devedor hoje (${brDate(report.today)})`, totals.balance], ['Estornado (fora dos totais)', totals.voided]].map(([label, value]) => (
              <div key={label} className="rounded border p-3">
                <p className="text-xs text-muted-foreground">{label}</p>
                <p className="text-lg font-bold">{money(value)}</p>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-2" role="tablist">
              {VIEWS.map(([id, label]) => (
                <button key={id} type="button" role="tab" aria-selected={view === id} onClick={() => setView(id)}
                  className={`min-h-11 rounded border px-3 py-2 text-sm ${view === id ? 'bg-primary text-primary-foreground' : ''}`}>
                  {label}
                </button>
              ))}
            </div>
            {podeExportar && (
              <button type="button" disabled={!!busy} onClick={download} data-testid="consumption-export"
                className="flex min-h-11 items-center gap-2 rounded border px-3 py-2 text-sm">
                <Download className="h-4 w-4" /> {busy === 'export' ? 'Gerando...' : 'Exportar planilha'}
              </button>
            )}
          </div>

          {report[view].length === 0 ? (
            <p className="rounded border p-4 text-center text-sm text-muted-foreground">Nenhum consumo no período.</p>
          ) : view === 'rows' ? <Details rows={report.rows} /> : view === 'by_employee' ? (
            <Table testId="consumption-by-employee" head={[['Funcionário'], ['Consumido', 1], ['Pago / descontado', 1], ['Saldo devedor hoje', 1]]}>
              {report.by_employee.map((p) => (
                <tr key={p.employee_id} className="border-t">
                  <td className="p-2">{p.employee}</td>
                  <td className="p-2 text-right">{money(p.consumed)}</td>
                  <td className="p-2 text-right">{money(p.paid)}</td>
                  <td className="p-2 text-right font-semibold">{money(p.balance)}</td>
                </tr>
              ))}
            </Table>
          ) : (
            <Table testId="consumption-by-item" head={[['Item'], ['Quantidade', 1], ['Lançamentos', 1], ['Total', 1]]}>
              {report.by_item.map((p, i) => (
                <tr key={i} className="border-t">
                  <td className="p-2">{p.item}</td>
                  <td className="p-2 text-right font-semibold">{p.quantity}</td>
                  <td className="p-2 text-right">{p.launches}</td>
                  <td className="p-2 text-right">{money(p.total)}</td>
                </tr>
              ))}
            </Table>
          )}
        </div>
      )}
    </section>
  );
}
