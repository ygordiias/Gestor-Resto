import React, { useState } from 'react';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from './ui/dialog';
import { toast } from 'sonner';
import { useAuth } from '../contexts/AuthContext';
import { tem } from '../lib/permissoes';
import EmployeeCreditDialog from './EmployeeCreditDialog';
import api from '../lib/api';
import { apiError } from '../lib/employeeCredit';

const money = value => Number(value || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
const today = () => {
  const fields = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit'
  }).formatToParts(new Date());
  const get = type => fields.find(x => x.type === type)?.value || '';
  return `${get('year')}-${get('month')}-${get('day')}`;
};

export default function FinancialModulesPanel() {
  const { user } = useAuth();
  const admin = tem(user, 'relatorios'); // 10% da semana: relatório
  const [creditOpen, setCreditOpen] = useState(false);
  const [feesOpen, setFeesOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feeWeek, setFeeWeek] = useState(today());
  const [fees, setFees] = useState(null);

  const loadFees = async () => {
    try {
      setBusy(true);
      const { data } = await api.get('/reports/service-fees/weekly', { params: { week: feeWeek } });
      setFees(data);
    } catch (error) { toast.error(apiError(error).message); }
    finally { setBusy(false); }
  };

  return (
    <>
      <div className="flex flex-wrap gap-2 rounded-lg border bg-card p-3">
        <Button type="button" variant="outline" onClick={() => setCreditOpen(true)} data-testid="employee-credit-panel-btn">
          Consumo de funcionários
        </Button>
        {admin && (
          <Button type="button" variant="outline" onClick={() => { setFeesOpen(true); setFees(null); }} data-testid="service-fees-panel-btn">
            Relatório semanal dos 10%
          </Button>
        )}
      </div>

      {creditOpen && <EmployeeCreditDialog open={creditOpen} onOpenChange={setCreditOpen} />}

      {admin && <Dialog open={feesOpen} onOpenChange={setFeesOpen}>
        <DialogContent className="max-w-2xl max-h-[88vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Taxa de serviço — relatório semanal</DialogTitle>
            <DialogDescription>Separação do valor cobrado de 10% e das vendas de produtos, sem confundir com lucro.</DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <div className="flex flex-wrap gap-2 items-end">
              <div><Label>Escolha qualquer dia da semana</Label><Input type="date" value={feeWeek} onChange={e => setFeeWeek(e.target.value)} /></div>
              <Button type="button" onClick={loadFees} disabled={busy}>Consultar semana</Button>
            </div>
            {fees && <>
              <p className="text-sm">Período: <strong>{fees.week_start} a {fees.week_end_inclusive}</strong> (São Paulo)</p>
              <div className="grid grid-cols-2 gap-2 text-sm">
                <div className="border rounded p-2">Vendas sem gorjeta<br /><strong>{money(fees.summary.product_sales)}</strong></div>
                <div className="border rounded p-2">Taxa de serviço cobrada<br /><strong>{money(fees.summary.service_fee)}</strong></div>
                <div className="border rounded p-2">Total de vendas presenciais<br /><strong>{money(fees.summary.gross_total)}</strong></div>
                <div className="border rounded p-2">Comandas conciliadas<br /><strong>{fees.summary.orders}</strong></div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm"><thead><tr className="border-b"><th className="text-left p-1">Dia</th><th className="text-right p-1">Produtos</th><th className="text-right p-1">10%</th><th className="text-right p-1">Total</th></tr></thead><tbody>
                  {(fees.rows || []).map(day => <tr key={day.date} className="border-b"><td className="p-1">{day.date}</td><td className="text-right p-1">{money(day.product_sales)}</td><td className="text-right p-1">{money(day.service_fee)}</td><td className="text-right p-1">{money(day.gross_total)}</td></tr>)}
                </tbody></table>
              </div>
              {!!fees.excluded_unreconciled?.length && <p className="text-sm text-red-600">Atenção: {fees.excluded_unreconciled.length} comanda(s) com pagamento inconsistente foram excluídas. Confira antes de fechar o relatório.</p>}
              <p className="text-xs text-muted-foreground">Gorjeta destacada não é lucro líquido. Este relatório não realiza rateio ou pagamento aos funcionários.</p>
            </>}
          </div>
        </DialogContent>
      </Dialog>}
    </>
  );
}
