// Conta de pontos: entrar com telefone + PIN, e criar a conta na tela do pedido confirmado.
import React, { useState } from 'react';
import { useFidelidade } from '../FidelidadeProvider';
import { PIN_OK, soPin } from '../fidelidade';
import { formatarTelefone, problemaTelefone } from '../../lib/telefone';
import { lerDados } from '../dadosCliente';
import { Certo, Estrela } from './Icones';

function CampoPin({ rotulo, valor, onMudar, novo, testId }) {
  return (
    <label className="loja-campo">{rotulo}
      <input className="loja-input loja-pin" type="password" inputMode="numeric" maxLength={6} autoComplete={novo ? 'new-password' : 'current-password'}
        value={valor} onChange={e => onMudar(soPin(e.target.value))} data-testid={testId} />
    </label>
  );
}

export function EntrarPontos() {
  const { entrar } = useFidelidade();
  const [telefone, setTelefone] = useState(() => formatarTelefone(lerDados()?.customer_phone || ''));
  const [pin, setPin] = useState('');
  const [erro, setErro] = useState('');
  const [enviando, setEnviando] = useState(false);
  const enviar = async (e) => {
    e.preventDefault();
    const problema = problemaTelefone(telefone) || (PIN_OK.test(pin) ? null : 'O PIN tem 6 números');
    if (problema) { setErro(problema); return; }
    setEnviando(true); setErro('');
    try { await entrar(telefone, pin); } catch (err) { setErro(err.message); setPin(''); setEnviando(false); }
  };
  return (
    <form className="loja-conta" onSubmit={enviar} noValidate data-testid="entrar-pontos">
      <h2 className="loja-titulo">Entrar na sua conta</h2>
      <label className="loja-campo">Telefone do pedido
        <input className="loja-input" type="tel" inputMode="tel" autoComplete="tel" placeholder="(16) 99999-9999" value={telefone}
          onChange={e => setTelefone(formatarTelefone(e.target.value))} data-testid="pontos-telefone" />
      </label>
      <CampoPin rotulo="PIN de 6 números" valor={pin} onMudar={setPin} testId="pontos-pin" />
      {erro && <p className="loja-erro" role="alert" data-testid="pontos-erro">{erro}</p>}
      <button type="submit" className="loja-botao" disabled={enviando} data-testid="pontos-entrar">{enviando ? 'Entrando…' : 'Entrar'}</button>
      <p className="loja-ajuda">Ainda não tem conta? Faça um pedido pelo site: na tela de pedido recebido você cria o seu PIN.</p>
    </form>
  );
}

export function CriarContaPontos({ trackingToken }) {
  const { pontos_ativo: ativo, conta, criarConta, carregando } = useFidelidade();
  const [pin, setPin] = useState('');
  const [repete, setRepete] = useState('');
  const [erro, setErro] = useState('');
  const [enviando, setEnviando] = useState(false);
  const [criou, setCriou] = useState(false);
  if (carregando || !ativo || !trackingToken) return null;
  if (conta) {
    return (
      <div className="loja-conta loja-conta-pronta" role="status" data-testid="conta-pronta">
        <Estrela t={28} />
        <p>{criou ? <><strong>Conta criada.</strong> Os pontos deste pedido entram quando ele for entregue.</>
          : <>Os pontos entram na conta {conta.telefone_mascarado} quando o pedido for entregue, se ele foi feito com esse telefone.</>}</p>
        {criou && <Certo t={22} />}
      </div>
    );
  }
  const enviar = async (e) => {
    e.preventDefault();
    if (!PIN_OK.test(pin)) { setErro('Escolha um PIN com 6 números'); return; }
    if (pin !== repete) { setErro('Os dois PINs precisam ser iguais'); return; }
    setEnviando(true); setErro('');
    try {
      setCriou(true);
      await criarConta({ tracking_token: trackingToken, pin, nome: lerDados()?.customer_name || undefined });
    } catch (err) { setCriou(false); setErro(err.message); setEnviando(false); }
  };
  return (
    <form className="loja-conta" onSubmit={enviar} noValidate data-testid="criar-conta">
      <h2 className="loja-titulo">Junte pontos com este pedido</h2>
      <p className="loja-ajuda">Crie um PIN de 6 números. Você entra com o telefone do pedido e o PIN, para ver o saldo e trocar por itens do cardápio.</p>
      <div className="loja-conta-pins">
        <CampoPin rotulo="PIN de 6 números" valor={pin} onMudar={setPin} novo testId="novo-pin" />
        <CampoPin rotulo="Repita o PIN" valor={repete} onMudar={setRepete} novo testId="repete-pin" />
      </div>
      {erro && <p className="loja-erro" role="alert" data-testid="conta-erro">{erro}</p>}
      <button type="submit" className="loja-botao" disabled={enviando} data-testid="criar-conta-botao">{enviando ? 'Criando…' : 'Criar minha conta'}</button>
      <p className="loja-ajuda">Guardamos o seu telefone e o saldo de pontos só para esta conta.</p>
    </form>
  );
}
