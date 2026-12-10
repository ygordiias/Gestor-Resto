// Reservas: agenda interna do salão (backend/reservations.py).
// Admin, caixa e garçom criam, editam e marcam "Chegou" (abre a mesa).
// Cancelar e "Não compareceu" só admin e caixa. Conflito de mesa: admin e caixa
// podem salvar mesmo assim informando um motivo, que fica no histórico.
// O status aparece sempre escrito (com ícone), nunca só pela cor.
import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Layout from '../components/Layout';
import { Card, CardContent } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Badge } from '../components/ui/badge';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '../components/ui/dialog';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Textarea } from '../components/ui/textarea';
import { reservationsAPI, tablesAPI } from '../lib/api';
import { useAuth } from '../contexts/AuthContext';
import socketService from '../lib/socket';
import { toast } from 'sonner';
import {
  CalendarDays, ChevronLeft, ChevronRight, Plus, Users, Phone, Clock, Pencil,
  CheckCircle2, XCircle, UserX, CalendarCheck, History, AlertTriangle, Settings2,
} from 'lucide-react';

const todayLocal = () => new Date().toLocaleDateString('sv-SE', { timeZone: 'America/Sao_Paulo' });
const shiftDay = (iso, days) => {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + days);
  return d.toLocaleDateString('sv-SE');
};
const dayLabel = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString('pt-BR', {
  weekday: 'long', day: '2-digit', month: '2-digit',
});
const fmtAt = (s) => { try { return new Date(s).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' }); } catch { return s; } };
const fmtPhone = (digits) => {
  if (!digits) return '';
  if (digits.length === 11) return `(${digits.slice(0, 2)}) ${digits.slice(2, 7)}-${digits.slice(7)}`;
  if (digits.length === 10) return `(${digits.slice(0, 2)}) ${digits.slice(2, 6)}-${digits.slice(6)}`;
  return digits;
};
const errorText = (e, fallback) => {
  const detail = e?.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (detail?.message) return detail.message;
  return fallback;
};

// Selo de status: texto + ícone + cor (a cor nunca é a única informação).
const STATUS = {
  confirmed: { label: 'Confirmada', icon: CalendarCheck, className: 'border-blue-600 text-blue-800 bg-blue-50' },
  arrived: { label: 'Chegou', icon: CheckCircle2, className: 'border-green-700 text-green-800 bg-green-50' },
  cancelled: { label: 'Cancelada', icon: XCircle, className: 'border-gray-500 text-gray-700 bg-gray-100 line-through decoration-1' },
  no_show: { label: 'Não compareceu', icon: UserX, className: 'border-red-700 text-red-800 bg-red-50' },
};
const HISTORY_LABELS = {
  created: 'Criada', edited: 'Editada', forced_conflict: 'Salva com conflito de mesa',
  arrived: 'Chegou', cancelled: 'Cancelada', no_show: 'Não compareceu',
};
const FIELD_LABELS = {
  customer_name: 'nome', customer_phone: 'telefone', date: 'data', time: 'hora',
  people: 'pessoas', table_id: 'mesa', note: 'observação',
};

function StatusBadge({ status }) {
  const s = STATUS[status] || { label: status, icon: CalendarDays, className: '' };
  const Icon = s.icon;
  return (
    <Badge variant="outline" className={`gap-1 text-xs font-semibold ${s.className}`} data-testid={`reservation-status-${status}`}>
      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
      {s.label}
    </Badge>
  );
}

const emptyForm = (date) => ({
  customer_name: '', customer_phone: '', date, time: '20:00', people: '2', table_id: '', note: '',
});

export default function ReservationsPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const role = user?.role;
  const isManager = ['admin', 'superadmin', 'cashier'].includes(role);
  const isAdmin = ['admin', 'superadmin'].includes(role);
  const canOpenOrder = ['admin', 'superadmin', 'waiter'].includes(role);

  const [day, setDay] = useState(todayLocal());
  const [list, setList] = useState([]);
  const [tables, setTables] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(emptyForm(todayLocal()));
  const [conflict, setConflict] = useState(null);
  const [forceReason, setForceReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [openHistory, setOpenHistory] = useState(null);
  const [windowMinutes, setWindowMinutes] = useState(90);
  const [windowDraft, setWindowDraft] = useState('90');

  const load = useCallback(async () => {
    try {
      const res = await reservationsAPI.list(day);
      setList(res.data);
    } catch (e) {
      toast.error(errorText(e, 'Erro ao carregar reservas'));
    } finally {
      setLoading(false);
    }
  }, [day]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    tablesAPI.getAll().then((r) => setTables([...r.data].sort((a, b) => a.number - b.number))).catch(() => {});
    reservationsAPI.getSettings().then((r) => {
      setWindowMinutes(r.data.conflict_window_minutes);
      setWindowDraft(String(r.data.conflict_window_minutes));
    }).catch(() => {});
  }, []);

  useEffect(() => {
    socketService.connect();
    socketService.on('reservations_updated', () => load());
    return () => socketService.off('reservations_updated');
  }, [load]);

  const openNew = () => {
    setEditing(null);
    setForm(emptyForm(day < todayLocal() ? todayLocal() : day));
    setConflict(null);
    setForceReason('');
    setShowForm(true);
  };

  const openEdit = (r) => {
    setEditing(r);
    setForm({
      customer_name: r.customer_name, customer_phone: fmtPhone(r.customer_phone), date: r.date, time: r.time,
      people: String(r.people), table_id: r.table_id || '', note: r.note || '',
    });
    setConflict(null);
    setForceReason('');
    setShowForm(true);
  };

  const save = async (force = false) => {
    const body = {
      customer_name: form.customer_name,
      customer_phone: form.customer_phone,
      date: form.date,
      time: form.time,
      people: parseInt(form.people, 10),
      table_id: form.table_id || null,
      note: form.note,
    };
    if (force) {
      if (!forceReason.trim()) {
        toast.error('Informe o motivo para salvar com conflito');
        return;
      }
      body.force_reason = forceReason.trim();
    }
    setSaving(true);
    try {
      if (editing) await reservationsAPI.update(editing.id, body);
      else await reservationsAPI.create(body);
      toast.success(editing ? 'Reserva atualizada' : 'Reserva criada');
      setShowForm(false);
      if (form.date !== day) setDay(form.date); else load();
    } catch (e) {
      const detail = e?.response?.data?.detail;
      if (e?.response?.status === 409 && detail && typeof detail === 'object') {
        setConflict(detail);
      } else {
        toast.error(errorText(e, 'Erro ao salvar reserva'));
      }
    } finally {
      setSaving(false);
    }
  };

  const changeStatus = async (r, status) => {
    let note;
    if (status !== 'arrived') {
      const label = status === 'cancelled' ? 'Cancelar' : 'Marcar "Não compareceu" em';
      note = window.prompt(`${label} a reserva de ${r.customer_name} (${r.time})?\nObservação (opcional):`, '');
      if (note === null) return;
    }
    try {
      const res = await reservationsAPI.setStatus(r.id, status, note || undefined);
      const { table, table_had_open_order: hadOrder } = res.data;
      if (status === 'arrived' && table) {
        if (hadOrder) toast.warning(`Mesa ${table.number} já estava com comanda aberta. Confira antes de lançar.`);
        else toast.success(`${r.customer_name} chegou. Mesa ${table.number} aberta.`);
        if (canOpenOrder) {
          navigate(`/order/${table.id}`, { state: { table } });
          return;
        }
      } else {
        toast.success(`Reserva: ${STATUS[status].label}`);
      }
      load();
    } catch (e) {
      toast.error(errorText(e, 'Erro ao atualizar reserva'));
    }
  };

  const saveWindow = async () => {
    const value = parseInt(windowDraft, 10);
    try {
      const res = await reservationsAPI.saveSettings({ conflict_window_minutes: value });
      setWindowMinutes(res.data.conflict_window_minutes);
      toast.success('Janela de conflito salva');
    } catch (e) {
      toast.error(errorText(e, 'Erro ao salvar'));
    }
  };

  const set = (key) => (e) => { setForm({ ...form, [key]: e.target.value }); setConflict(null); };
  const active = list.filter((r) => r.status === 'confirmed' || r.status === 'arrived');
  const people = active.reduce((sum, r) => sum + (r.people || 0), 0);

  return (
    <Layout title="Reservas">
      <div className="space-y-4" data-testid="reservations-page">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="flex items-center gap-2">
            <Button variant="outline" size="icon" onClick={() => setDay(shiftDay(day, -1))} aria-label="Dia anterior">
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <Input type="date" value={day} onChange={(e) => e.target.value && setDay(e.target.value)}
              className="w-40" data-testid="reservations-day" />
            <Button variant="outline" size="icon" onClick={() => setDay(shiftDay(day, 1))} aria-label="Próximo dia">
              <ChevronRight className="h-4 w-4" />
            </Button>
            {day !== todayLocal() && (
              <Button variant="ghost" onClick={() => setDay(todayLocal())}>Hoje</Button>
            )}
          </div>
          <Button onClick={openNew} data-testid="new-reservation-btn">
            <Plus className="h-4 w-4 mr-1" /> Nova reserva
          </Button>
        </div>

        <p className="text-sm text-muted-foreground capitalize">
          {dayLabel(day)} · {active.length} reserva(s) ativa(s) · {people} pessoa(s)
        </p>

        {loading ? (
          <div className="animate-pulse text-primary">Carregando reservas...</div>
        ) : list.length === 0 ? (
          <Card><CardContent className="p-6 text-center text-muted-foreground">Nenhuma reserva neste dia.</CardContent></Card>
        ) : (
          <div className="space-y-2">
            {list.map((r) => (
              <Card key={r.id} data-testid={`reservation-${r.id}`}>
                <CardContent className="p-3 sm:p-4">
                  <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-heading text-lg flex items-center gap-1">
                          <Clock className="h-4 w-4" aria-hidden="true" />{r.time}
                        </span>
                        <span className="font-semibold truncate">{r.customer_name}</span>
                        <StatusBadge status={r.status} />
                      </div>
                      <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
                        <span className="flex items-center gap-1"><Users className="h-3.5 w-3.5" aria-hidden="true" />{r.people} pessoa(s)</span>
                        <span>{r.table_number != null ? `Mesa ${r.table_number}` : 'Sem mesa definida'}</span>
                        {r.customer_phone && (
                          <a href={`tel:${r.customer_phone}`} className="flex items-center gap-1 underline">
                            <Phone className="h-3.5 w-3.5" aria-hidden="true" />{fmtPhone(r.customer_phone)}
                          </a>
                        )}
                      </div>
                      {r.note && <p className="text-sm">{r.note}</p>}
                      <button type="button" className="text-xs text-muted-foreground flex items-center gap-1 hover:underline"
                        onClick={() => setOpenHistory(openHistory === r.id ? null : r.id)}>
                        <History className="h-3 w-3" aria-hidden="true" />
                        {openHistory === r.id ? 'Esconder histórico' : `Histórico (${(r.history || []).length})`}
                      </button>
                      {openHistory === r.id && (
                        <ul className="text-xs text-muted-foreground border-l pl-2 space-y-0.5">
                          {(r.history || []).map((h, i) => (
                            <li key={i}>
                              {fmtAt(h.at)}: <strong>{HISTORY_LABELS[h.action] || h.action}</strong> por {h.by_name || '?'}
                              {h.fields?.length ? ` (${h.fields.map((f) => FIELD_LABELS[f] || f).join(', ')})` : ''}
                              {h.reason ? `. Motivo: ${h.reason}` : ''}
                              {h.note ? `. Obs.: ${h.note}` : ''}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                    {r.status === 'confirmed' && (
                      <div className="flex flex-wrap gap-2 sm:justify-end shrink-0">
                        <Button size="sm" onClick={() => changeStatus(r, 'arrived')} data-testid={`arrived-${r.id}`}>
                          <CheckCircle2 className="h-4 w-4 mr-1" /> Chegou
                        </Button>
                        <Button size="sm" variant="outline" onClick={() => openEdit(r)}>
                          <Pencil className="h-4 w-4 mr-1" /> Editar
                        </Button>
                        {isManager && (
                          <>
                            <Button size="sm" variant="outline" onClick={() => changeStatus(r, 'no_show')}>
                              <UserX className="h-4 w-4 mr-1" /> Não compareceu
                            </Button>
                            <Button size="sm" variant="outline" className="text-destructive" onClick={() => changeStatus(r, 'cancelled')}>
                              <XCircle className="h-4 w-4 mr-1" /> Cancelar
                            </Button>
                          </>
                        )}
                      </div>
                    )}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}

        {isAdmin && (
          <Card>
            <CardContent className="p-3 sm:p-4 flex flex-col sm:flex-row sm:items-end gap-2">
              <div className="flex-1">
                <Label htmlFor="window" className="flex items-center gap-1">
                  <Settings2 className="h-4 w-4" aria-hidden="true" /> Janela de conflito da mesa (minutos)
                </Label>
                <p className="text-xs text-muted-foreground">
                  Duas reservas na mesma mesa a menos de {windowMinutes} min uma da outra são consideradas conflito.
                </p>
              </div>
              <Input id="window" type="number" min={15} max={480} step={15} className="w-28"
                value={windowDraft} onChange={(e) => setWindowDraft(e.target.value)} />
              <Button variant="outline" onClick={saveWindow}>Salvar</Button>
            </CardContent>
          </Card>
        )}
      </div>

      <Dialog open={showForm} onOpenChange={setShowForm}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>{editing ? 'Editar reserva' : 'Nova reserva'}</DialogTitle>
          </DialogHeader>
          <div className="grid grid-cols-2 gap-3">
            <div className="col-span-2">
              <Label htmlFor="r-name">Nome</Label>
              <Input id="r-name" value={form.customer_name} onChange={set('customer_name')} maxLength={80} />
            </div>
            <div className="col-span-2">
              <Label htmlFor="r-phone">Telefone (opcional)</Label>
              <Input id="r-phone" type="tel" value={form.customer_phone} onChange={set('customer_phone')} placeholder="(11) 99999-9999" />
            </div>
            <div>
              <Label htmlFor="r-date">Data</Label>
              <Input id="r-date" type="date" value={form.date} onChange={set('date')} />
            </div>
            <div>
              <Label htmlFor="r-time">Hora</Label>
              <Input id="r-time" type="time" value={form.time} onChange={set('time')} />
            </div>
            <div>
              <Label htmlFor="r-people">Pessoas</Label>
              <Input id="r-people" type="number" min={1} max={100} value={form.people} onChange={set('people')} />
            </div>
            <div>
              <Label htmlFor="r-table">Mesa</Label>
              <select id="r-table" value={form.table_id} onChange={set('table_id')}
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm">
                <option value="">Sem mesa definida</option>
                {tables.map((t) => (
                  <option key={t.id} value={t.id}>Mesa {t.number} ({t.capacity} lugares)</option>
                ))}
              </select>
            </div>
            <div className="col-span-2">
              <Label htmlFor="r-note">Observação</Label>
              <Textarea id="r-note" value={form.note} onChange={set('note')} maxLength={300} rows={2} />
            </div>
            <p className="col-span-2 text-xs text-muted-foreground">
              Nome e telefone são dados pessoais: use só para a reserva.
            </p>
          </div>

          {conflict && (
            <div className="rounded-md border border-amber-600 bg-amber-50 p-3 text-sm space-y-2" role="alert">
              <p className="flex items-start gap-1 font-medium text-amber-900">
                <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" aria-hidden="true" />
                Conflito: {conflict.message}
              </p>
              {conflict.can_force ? (
                <>
                  <Label htmlFor="r-force">Motivo para salvar mesmo assim (fica no histórico)</Label>
                  <Input id="r-force" value={forceReason} onChange={(e) => setForceReason(e.target.value)} maxLength={200}
                    placeholder="Ex.: mesas juntadas" />
                </>
              ) : (
                <p className="text-amber-900">Escolha outra mesa ou horário. Só admin ou caixa podem salvar com conflito.</p>
              )}
            </div>
          )}

          <DialogFooter>
            <Button variant="outline" onClick={() => setShowForm(false)}>Fechar</Button>
            {conflict?.can_force ? (
              <Button onClick={() => save(true)} disabled={saving}>Salvar com conflito</Button>
            ) : (
              <Button onClick={() => save(false)} disabled={saving || !!conflict}>Salvar</Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Layout>
  );
}
