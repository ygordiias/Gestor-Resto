// Conta de pontos: "Criar conta" e "Já tenho conta" na aba Pontos, e o convite na tela do pedido confirmado.
import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useFidelidade } from '../FidelidadeProvider';
import { PIN_OK, soPin } from '../fidelidade';
import { formatarTelefone, problemaTelefone } from '../../lib/telefone';
import { lerDados } from '../dadosCliente';
import { loja } from '../rotas';
import { Certo, Estrela } from './Icones';

// Cadastro feito antes do primeiro pedido: o servidor confirma a conta quando o pedido chega.
export const contaPendente = (conta) => conta?.confirmada === false;

function CampoPin({ rotulo, valor, onMudar, novo, testId }) {
  return (
    <label className="loja-campo">{rotulo}
      <input className="loja-input loja-pin" type="password" inputMode="numeric" maxLength={6} autoComplete={novo ? 'new-password' : 'current-password'}
        value={valor} onChange={e => onMudar(soPin(e.target.value))} data-testid={testId} />
    </label>
  );
}

function CampoNome({ valor, onMudar }) {
  return (
    <label className="loja-campo">Seu nome
      <input className="loja-input" type="text" autoComplete="name" maxLength={60} value={valor}
        onChange={e => onMudar(e.target.value)} data-testid="conta-nome" />
    </label>
  );
}

function CampoTelefone({ valor, onMudar, fixo }) {
  return (
    <label className="loja-campo">{fixo ? 'Telefone do pedido' : 'Telefone com DDD'}
      <input className="loja-input" type="tel" inputMode="tel" autoComplete="tel" placeholder="(16) 99999-9999" value={valor} readOnly={fixo}
        onChange={e => onMudar(formatarTelefone(e.target.value))} data-testid="pontos-telefone" />
    </label>
  );
}

function PinsNovos({ pin, setPin, repete, setRepete }) {
  return (
    <div className="loja-conta-pins">
      <CampoPin rotulo="PIN de 6 números" valor={pin} onMudar={setPin} novo testId="novo-pin" />
      <CampoPin rotulo="Repita o PIN" valor={repete} onMudar={setRepete} novo testId="repete-pin" />
    </div>
  );
}

const problemaPins = (pin, repete) => {
  if (!PIN_OK.test(pin)) return 'Escolha um PIN com 6 números';
  return pin === repete ? null : 'Os dois PINs precisam ser iguais';
};
const problemaNome = (nome) => (nome.trim().length < 2 ? 'Informe seu nome' : null);

function EntrarPontos({ telefone, setTelefone, onCriar }) {
  const { entrar } = useFidelidade();
  const [pin, setPin] = useState('');
  const [erro, setErro] = useState('');
  const [semCadastro, setSemCadastro] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const enviar = async (e) => {
    e.preventDefault();
    setSemCadastro(false);
    const problema = problemaTelefone(telefone) || (PIN_OK.test(pin) ? null : 'O PIN tem 6 números');
    if (problema) { setErro(problema); return; }
    setEnviando(true); setErro('');
    try { await entrar(telefone, pin); } catch (err) {
      // 401 é igual para PIN errado e telefone sem conta: o convite aparece nos dois casos.
      setErro(err.message); setSemCadastro(err.status === 401); setPin(''); setEnviando(false);
    }
  };
  return (
    <form className="loja-conta-form" onSubmit={enviar} noValidate data-testid="entrar-pontos">
      <CampoTelefone valor={telefone} onMudar={setTelefone} />
      <CampoPin rotulo="PIN de 6 números" valor={pin} onMudar={setPin} testId="pontos-pin" />
      {erro && <p className="loja-erro" role="alert" data-testid="pontos-erro">{erro}</p>}
      {semCadastro && (
        <div className="loja-conta-convite" data-testid="sem-cadastro">
          <p>Ainda não tem cadastro? Crie em 1 minuto.</p>
          <button type="button" className="loja-botao loja-botao-escuro" onClick={onCriar} data-testid="sem-cadastro-criar">Criar conta</button>
        </div>
      )}
      <button type="submit" className="loja-botao" disabled={enviando} data-testid="pontos-entrar">{enviando ? 'Entrando…' : 'Entrar'}</button>
      <p className="loja-ajuda">Esqueceu o PIN? Fale com a loja pelo WhatsApp.</p>
    </form>
  );
}

function CadastroPontos({ telefone, setTelefone }) {
  const { cadastrar } = useFidelidade();
  const [nome, setNome] = useState(() => lerDados()?.customer_name || '');
  const [pin, setPin] = useState('');
  const [repete, setRepete] = useState('');
  const [erro, setErro] = useState('');
  const [enviando, setEnviando] = useState(false);
  const enviar = async (e) => {
    e.preventDefault();
    const problema = problemaNome(nome) || problemaTelefone(telefone) || problemaPins(pin, repete);
    if (problema) { setErro(problema); return; }
    setEnviando(true); setErro('');
    try { await cadastrar({ nome: nome.trim(), telefone, pin }); } catch (err) { setErro(err.message); setEnviando(false); }
  };
  return (
    <form className="loja-conta-form" onSubmit={enviar} noValidate data-testid="cadastro-pontos">
      <CampoNome valor={nome} onMudar={setNome} />
      <CampoTelefone valor={telefone} onMudar={setTelefone} />
      <PinsNovos {...{ pin, setPin, repete, setRepete }} />
      {erro && <p className="loja-erro" role="alert" data-testid="cadastro-erro">{erro}</p>}
      <button type="submit" className="loja-botao" disabled={enviando} data-testid="cadastro-enviar">{enviando ? 'Criando…' : 'Criar minha conta'}</button>
      <p className="loja-ajuda">Use o mesmo telefone dos seus pedidos. Guardamos o nome, o telefone e o saldo só para esta conta.</p>
    </form>
  );
}

// `modo` fica na página: "Entrar para trocar", nas recompensas, abre o "Já tenho conta".
export function AcessoPontos({ modo, onModo }) {
  const [telefone, setTelefone] = useState(() => formatarTelefone(lerDados()?.customer_phone || ''));
  return (
    <section className="loja-conta" aria-label="Sua conta de pontos" data-testid="acesso-pontos">
      <div className="loja-conta-modos">
        {[['criar', 'Criar conta'], ['entrar', 'Já tenho conta']].map(([id, nome]) => (
          <button key={id} type="button" aria-pressed={modo === id} onClick={() => onModo(id)} data-testid={`modo-${id}`}>
            {modo === id && <Certo t={16} />}{nome}
          </button>
        ))}
      </div>
      {modo === 'criar'
        ? <CadastroPontos telefone={telefone} setTelefone={setTelefone} />
        : <EntrarPontos telefone={telefone} setTelefone={setTelefone} onCriar={() => onModo('criar')} />}
    </section>
  );
}

// `cliente`: nome e telefone digitados no pedido (vêm da sacola, mesmo sem "Lembrar neste aparelho").
export function CriarContaPontos({ trackingToken, cliente }) {
  const { pontos_ativo: ativo, conta, criarConta, carregando, recarregarConta } = useFidelidade();
  const navigate = useNavigate();
  const [dados] = useState(() => cliente || lerDados() || {});
  const [nome, setNome] = useState(dados.customer_name || '');
  const [pin, setPin] = useState('');
  const [repete, setRepete] = useState('');
  const [erro, setErro] = useState('');
  const [jaTem, setJaTem] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [criou, setCriou] = useState(false);
  // O pedido pode ter acabado de confirmar o cadastro feito na aba Pontos.
  useEffect(() => { recarregarConta(); }, [recarregarConta, trackingToken]);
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
    const problema = problemaNome(nome) || problemaPins(pin, repete);
    if (problema) { setErro(problema); return; }
    setEnviando(true); setErro(''); setJaTem(false);
    try {
      setCriou(true);
      await criarConta({ tracking_token: trackingToken, pin, nome: nome.trim() });
    } catch (err) { setCriou(false); setErro(err.message); setJaTem(err.status === 409); setEnviando(false); }
  };
  const irEntrar = () => navigate(loja('/pontos'), { state: { modo: 'entrar' } });
  return (
    <form className="loja-conta" onSubmit={enviar} noValidate data-testid="criar-conta">
      <h2 className="loja-titulo">Quer ganhar pontos com este pedido? Crie sua conta</h2>
      <p className="loja-ajuda">Falta só escolher um PIN. Com o telefone e o PIN você vê o saldo e troca por itens do cardápio.</p>
      <CampoNome valor={nome} onMudar={setNome} />
      {dados.customer_phone && <CampoTelefone valor={formatarTelefone(dados.customer_phone)} fixo />}
      <PinsNovos {...{ pin, setPin, repete, setRepete }} />
      {erro && <p className="loja-erro" role="alert" data-testid="conta-erro">{erro}</p>}
      {jaTem && <button type="button" className="loja-botao loja-botao-escuro" onClick={irEntrar} data-testid="conta-entrar">Entrar na minha conta</button>}
      <button type="submit" className="loja-botao" disabled={enviando} data-testid="criar-conta-botao">{enviando ? 'Criando…' : 'Criar minha conta'}</button>
      {!jaTem && <button type="button" className="loja-link" onClick={irEntrar} data-testid="conta-ja-tenho">Já tenho conta</button>}
      <p className="loja-ajuda">Guardamos o seu nome, o telefone e o saldo de pontos só para esta conta.</p>
    </form>
  );
}
