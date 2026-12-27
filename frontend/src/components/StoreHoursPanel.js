// Configurações › Funcionamento: o horário único da loja. Vale para o pedido
// pelo site (delivery e retirada: fora do horário a loja aparece "Fechado agora"
// e não recebe pedido) e para a página de reservas.
import React, { useEffect, useState } from 'react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from './ui/card';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { toast } from 'sonner';
import { Loader2, Save } from 'lucide-react';
import { storeHoursAPI } from '../lib/api';
import { WEEKDAYS, parseClosedDates } from '../lib/storeHours';

const errorText = (e, fallback) => {
  const detail = e?.response?.data?.detail;
  return typeof detail === 'string' ? detail : fallback;
};

export default function StoreHoursPanel() {
  const [schedule, setSchedule] = useState(null);
  const [closedText, setClosedText] = useState('');
  // Dias (1 = segunda ... 7 = domingo) em que a loja só entrega: sem retirada e sem reserva.
  const [deliveryOnly, setDeliveryOnly] = useState([]);
  const [status, setStatus] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    storeHoursAPI.get()
      .then(({ data }) => {
        setSchedule(data.schedule || {});
        setClosedText((data.closed_dates || []).join(', '));
        setDeliveryOnly((data.delivery_only_days || []).map(Number));
        setStatus(data.status || null);
      })
      .catch((e) => toast.error(errorText(e, 'Erro ao carregar o horário')));
  }, []);

  if (!schedule) {
    return (
      <div className="flex justify-center py-10" data-testid="store-hours-loading">
        <Loader2 className="h-6 w-6 animate-spin text-primary" />
      </div>
    );
  }

  const setDay = (d, value) => setSchedule({ ...schedule, [d]: value });

  const setDayDeliveryOnly = (d, on) => setDeliveryOnly((list) => {
    const others = list.filter((x) => x !== Number(d));
    return on ? [...others, Number(d)].sort() : others;
  });

  const save = async () => {
    setSaving(true);
    try {
      const { data } = await storeHoursAPI.save({
        schedule,
        closed_dates: parseClosedDates(closedText),
        // Dia fechado não leva a marca de só delivery.
        delivery_only_days: deliveryOnly.filter((d) => schedule[String(d)]),
      });
      setSchedule(data.schedule);
      setClosedText((data.closed_dates || []).join(', '));
      setDeliveryOnly((data.delivery_only_days || []).map(Number));
      setStatus(data.status || null);
      toast.success('Horário de funcionamento salvo');
    } catch (e) {
      toast.error(errorText(e, 'Erro ao salvar o horário'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card data-testid="store-hours-panel">
      <CardHeader>
        <CardTitle className="font-heading">Horário de funcionamento</CardTitle>
        <CardDescription>
          Um só horário para o pedido pelo site (entrega e retirada) e para as reservas.
          Fora dele, o site mostra "Fechado agora" e não recebe pedidos.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        {status?.configured && (
          <p className="font-medium" data-testid="store-hours-status">
            Situação agora: {status.label}
          </p>
        )}
        {status && !status.configured && (
          <p className="text-amber-800" data-testid="store-hours-status">
            Nenhum dia marcado: o site recebe pedidos a qualquer hora e a página de reservas fica fechada.
          </p>
        )}
        <p className="text-xs text-muted-foreground">
          Fechamento depois da meia-noite vale para a mesma noite (ex.: sexta 19:00 às 01:00).
        </p>
        <p className="text-xs text-muted-foreground">
          "Só delivery": nesse dia o site só aceita pedido para entrega, sem retirada e sem reserva de mesa.
        </p>
        <div className="space-y-2">
          {WEEKDAYS.map(([d, label]) => {
            const h = schedule[d];
            return (
              <div key={d} className="grid grid-cols-[5.5rem_1fr_auto_1fr] sm:grid-cols-[5.5rem_1fr_auto_1fr_8rem] items-center gap-2">
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={!!h} data-testid={`store-day-${d}`}
                    onChange={(e) => setDay(d, e.target.checked ? { open: '19:00', close: '00:00' } : null)} />
                  {label}
                </label>
                {h ? (
                  <>
                    <Input type="time" className="min-w-0" value={h.open} aria-label={`${label}: abre`}
                      onChange={(e) => setDay(d, { ...h, open: e.target.value })} />
                    <span>às</span>
                    <Input type="time" className="min-w-0" value={h.close} aria-label={`${label}: fecha`}
                      onChange={(e) => setDay(d, { ...h, close: e.target.value })} />
                    <label className="col-start-2 col-span-3 sm:col-start-auto sm:col-span-1 flex items-center gap-2 py-1">
                      <input type="checkbox" checked={deliveryOnly.includes(Number(d))}
                        data-testid={`store-delivery-only-${d}`} aria-label={`${label}: só delivery`}
                        onChange={(e) => setDayDeliveryOnly(d, e.target.checked)} />
                      Só delivery
                    </label>
                  </>
                ) : <span className="col-span-3 text-muted-foreground">Fechado</span>}
              </div>
            );
          })}
        </div>
        <div className="space-y-1">
          <Label htmlFor="store-closed-dates">Datas fechadas (AAAA-MM-DD, separadas por vírgula)</Label>
          <Input id="store-closed-dates" value={closedText} placeholder="2026-12-24, 2026-12-31"
            onChange={(e) => setClosedText(e.target.value)} />
        </div>
        <Button onClick={save} disabled={saving} data-testid="store-hours-save">
          {saving ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Save className="h-4 w-4 mr-2" />}
          Salvar horário
        </Button>
      </CardContent>
    </Card>
  );
}
