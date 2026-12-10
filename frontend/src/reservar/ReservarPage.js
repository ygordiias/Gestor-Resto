// Página pública de reservas do EMAÚS: /reservar (link da bio do Instagram).
// Sem login. Só envia um PEDIDO de reserva (status pendente); a equipe confirma
// pelo WhatsApp. A API pública não devolve nenhuma reserva, mesa ou ocupação.
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import axios from 'axios';
import { nightLabel, whatsappLink, isValidPhone } from './whatsapp';
import './reservar.css';

const API = `${process.env.REACT_APP_BACKEND_URL || ''}/api/public/reservas`;

const empty = { customer_name: '', customer_phone: '', people: '', area: '', date: '', time: '', note: '', consent: false };

function Header() {
  return (
    <header className="rsv-head">
      <div className="rsv-wrap">
        <p className="rsv-tag">A primeira Hamburgueria Cristã</p>
        <h1>Reserva de mesas <span className="rsv-mus">EMAÚS</span></h1>
        <p>Que bom ter você com a gente! Preencha abaixo e a nossa equipe confirma pelo WhatsApp.</p>
      </div>
    </header>
  );
}

export default function ReservarPage() {
  const [cfg, setCfg] = useState(null);
  const [loadError, setLoadError] = useState(false);
  const [form, setForm] = useState(empty);
  const [website, setWebsite] = useState(''); // campo isca
  const [error, setError] = useState('');
  const [invalid, setInvalid] = useState({});
  const [sending, setSending] = useState(false);
  const [done, setDone] = useState(null);

  const load = useCallback(async () => {
    setLoadError(false);
    try {
      const res = await axios.get(`${API}/config`);
      setCfg(res.data);
    } catch (e) {
      setLoadError(true);
    }
  }, []);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { document.title = 'Reserva de mesas | EMAÚS'; }, []);

  const times = useMemo(
    () => (cfg?.days || []).find((d) => d.date === form.date)?.times || [],
    [cfg, form.date],
  );
  const areaLabel = (key) => (cfg?.areas || []).find((a) => a.key === key)?.label || '';
  const tolerance = cfg?.tolerance_minutes ?? 40;

  const set = (key) => (e) => {
    const value = e.target.type === 'checkbox' ? e.target.checked : e.target.value;
    setForm((f) => ({ ...f, [key]: value, ...(key === 'date' ? { time: '' } : {}) }));
    setInvalid((v) => ({ ...v, [key]: false }));
    setError('');
  };

  const submit = async (e) => {
    e.preventDefault();
    const bad = {};
    if (!form.customer_name.trim()) bad.customer_name = true;
    if (!isValidPhone(form.customer_phone)) bad.customer_phone = true;
    const people = parseInt(form.people, 10);
    if (!people || people < 1) bad.people = true;
    if (!form.area) bad.area = true;
    if (!form.date) bad.date = true;
    if (!form.time) bad.time = true;
    if (!form.consent) bad.consent = true;
    setInvalid(bad);
    if (bad.customer_phone && Object.keys(bad).length === 1) {
      setError('Confira o telefone: coloque o DDD e o número, ex.: (16) 99999-9999.');
      return;
    }
    if (Object.keys(bad).length) {
      setError(bad.consent && Object.keys(bad).length === 1
        ? 'Para reservar, aceite a política de privacidade.'
        : 'Preencha os campos marcados: nome, telefone, pessoas, ambiente, data e horário.');
      return;
    }
    setSending(true);
    setError('');
    try {
      await axios.post(API, {
        ...form, people, customer_name: form.customer_name.trim(), website, form_token: cfg.form_token,
      });
      setDone({ name: form.customer_name.trim(), date: form.date, time: form.time, people,
                areaLabel: areaLabel(form.area) });
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err) {
      const detail = err?.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Não conseguimos enviar agora. Tente de novo em instantes.');
      if (err?.response?.status === 400 && /expirou/.test(detail || '')) load();
    } finally {
      setSending(false);
    }
  };

  const again = () => {
    setDone(null);
    setForm(empty);
    setWebsite('');
    load(); // novo token de formulário
  };

  let body;
  if (loadError) {
    body = (
      <div className="rsv-card">
        <p className="rsv-msg err" role="alert">Não conseguimos abrir as reservas agora.</p>
        <button type="button" className="rsv-btn" onClick={load}>Tentar de novo</button>
      </div>
    );
  } else if (!cfg) {
    body = <div className="rsv-card"><p>Carregando…</p></div>;
  } else if (done) {
    const link = whatsappLink(cfg.whatsapp, done);
    body = (
      <div className="rsv-card rsv-done" data-testid="reserva-sucesso">
        <h2>✅ Obrigado, {done.name.split(' ')[0]}!</h2>
        <p className="rsv-msg ok" role="status">
          Reserva enviada! Lembre-se: tolerância de {tolerance} minutos. Vamos confirmar pelo WhatsApp.
        </p>
        <dl className="rsv-sum">
          <div><dt>Nome</dt><dd>{done.name}</dd></div>
          <div><dt>Data</dt><dd>{nightLabel(done.date)}</dd></div>
          <div><dt>Horário</dt><dd>{done.time}</dd></div>
          <div><dt>Pessoas</dt><dd>{done.people}</dd></div>
          <div><dt>Ambiente</dt><dd>{done.areaLabel}</dd></div>
        </dl>
        {link && (
          <a className="rsv-wa" href={link} target="_blank" rel="noopener noreferrer" data-testid="reserva-whatsapp">
            💬 Avisar no WhatsApp do EMAÚS
          </a>
        )}
        <button type="button" className="rsv-again" onClick={again}>Fazer outra reserva</button>
      </div>
    );
  } else if (!cfg.enabled) {
    const link = cfg.whatsapp ? `https://wa.me/${cfg.whatsapp}` : null;
    body = (
      <div className="rsv-card">
        <p className="rsv-msg" role="status">{cfg.message}</p>
        {link && <a className="rsv-wa" href={link} target="_blank" rel="noopener noreferrer">💬 Falar no WhatsApp do EMAÚS</a>}
      </div>
    );
  } else {
    body = (
      <form className="rsv-card" onSubmit={submit} noValidate data-testid="reserva-form">
        <div className="rsv-grid">
          <div className="rsv-full">
            <label htmlFor="r-nome">Nome da reserva</label>
            <input id="r-nome" value={form.customer_name} onChange={set('customer_name')} maxLength={80}
              autoComplete="name" required aria-invalid={!!invalid.customer_name} />
          </div>
          <div className="rsv-full">
            <label htmlFor="r-tel">Telefone (WhatsApp) <small>com DDD, para confirmarmos</small></label>
            <input id="r-tel" type="tel" inputMode="tel" autoComplete="tel" maxLength={20} required
              placeholder="(16) 99999-9999" value={form.customer_phone} onChange={set('customer_phone')}
              aria-invalid={!!invalid.customer_phone} />
          </div>
          <div className="rsv-full">
            <label htmlFor="r-pessoas">Nº de pessoas</label>
            <input id="r-pessoas" type="number" inputMode="numeric" min={1} max={cfg.max_people} required
              value={form.people} onChange={set('people')} aria-invalid={!!invalid.people} />
          </div>
          <div className="rsv-full" role="radiogroup" aria-labelledby="r-amb-l">
            <span className="rsv-legend" id="r-amb-l">Ambiente</span>
            <div className="rsv-areas">
              {cfg.areas.map((a) => (
                <label key={a.key} className={form.area === a.key ? 'on' : ''}
                  style={invalid.area ? { borderColor: 'var(--err)' } : undefined}>
                  <input type="radio" name="area" value={a.key} checked={form.area === a.key} onChange={set('area')} />
                  <span>{a.label}</span>
                </label>
              ))}
            </div>
          </div>
          <div>
            <label htmlFor="r-data">Data</label>
            <select id="r-data" value={form.date} onChange={set('date')} required aria-invalid={!!invalid.date}>
              <option value="">Escolha o dia</option>
              {cfg.days.map((d) => <option key={d.date} value={d.date}>{nightLabel(d.date)}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="r-hora">Horário</label>
            <select id="r-hora" value={form.time} onChange={set('time')} required disabled={!form.date}
              aria-invalid={!!invalid.time}>
              <option value="">{form.date ? 'Escolha o horário' : 'Escolha o dia antes'}</option>
              {times.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
          <div className="rsv-full">
            <label htmlFor="r-obs">Observações <small>(opcional)</small></label>
            <textarea id="r-obs" maxLength={300} value={form.note} onChange={set('note')}
              placeholder="Ex.: aniversário, cadeira de bebê" />
          </div>
          <div className="rsv-hp" aria-hidden="true">
            <label htmlFor="r-site">Site</label>
            <input id="r-site" name="website" tabIndex={-1} autoComplete="off" value={website}
              onChange={(e) => setWebsite(e.target.value)} />
          </div>
          <div className="rsv-full">
            <label className="rsv-consent" htmlFor="r-ok">
              <input id="r-ok" type="checkbox" checked={form.consent} onChange={set('consent')}
                aria-invalid={!!invalid.consent} />
              <span>
                Concordo que o EMAÚS use meu nome e telefone só para gerenciar esta reserva, conforme a{' '}
                <a href="/privacidade" target="_blank" rel="noopener noreferrer">política de privacidade</a>.
              </span>
            </label>
          </div>
        </div>
        <p className="rsv-tol" data-testid="reserva-tolerancia">
          ⏱️ Tolerância de {tolerance} minutos. Depois desse tempo, a mesa pode ser liberada para outros clientes.
          Se for atrasar, avise a gente pelo WhatsApp.
        </p>
        <button className="rsv-btn" type="submit" disabled={sending}>{sending ? 'Enviando…' : 'Reservar'}</button>
        {error && <p className="rsv-msg err" role="alert" data-testid="reserva-erro">{error}</p>}
      </form>
    );
  }

  return (
    <div className="rsv">
      <Header />
      <main className="rsv-wrap">{body}</main>
      <footer className="rsv-foot">EMAÚS · <a href="/privacidade">Política de privacidade</a></footer>
    </div>
  );
}
