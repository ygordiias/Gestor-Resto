// Cupons e pontos para o site todo. Se /public/fidelidade falhar, não existir ou vier desligado,
// tudo fica "Em breve" e a sacola funciona normalmente.
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { DESLIGADA, lerFidelidade } from './fidelidade';
import { apagarSessao, guardarSessao, lerSessao } from './sessaoPontos';
import { aoMudar } from './dadosCliente';

const API = process.env.REACT_APP_BACKEND_URL;
const nada = () => {};
const Ctx = createContext({
  ...DESLIGADA, carregando: false, conta: null, token: null, cupom: null, recompensa: null, setCupom: nada, setRecompensa: nada,
  entrar: nada, cadastrar: nada, criarConta: nada, sair: nada, recarregarConta: nada,
});

async function chamar(caminho, { corpo, token } = {}) {
  let res;
  try {
    res = await fetch(`${API}/api/public${caminho}`, {
      method: corpo ? 'POST' : 'GET',
      headers: { ...(corpo ? { 'Content-Type': 'application/json' } : {}), ...(token ? { 'X-Loja-Token': token } : {}) },
      ...(corpo ? { body: JSON.stringify(corpo) } : {}),
    });
  } catch (_) {
    throw Object.assign(new Error('Sem conexão agora. Tente de novo.'), { status: 0 });
  }
  const dados = await res.json().catch(() => ({}));
  if (!res.ok) {
    const texto = typeof dados.detail === 'string' ? dados.detail : 'Não deu certo agora. Tente de novo em instantes.';
    throw Object.assign(new Error(texto), { status: res.status });
  }
  return dados;
}

export const validarCupom = (corpo) => chamar('/cupom/validar', { corpo });

export function FidelidadeProvider({ children }) {
  const [regras, setRegras] = useState(DESLIGADA);
  const [carregando, setCarregando] = useState(true);
  const [token, setToken] = useState(() => lerSessao());
  const [conta, setConta] = useState(null);
  const [cupom, setCupom] = useState(null);
  const [recompensa, setRecompensa] = useState(null);
  const tokenAtual = useRef(token);
  tokenAtual.current = token;

  useEffect(() => {
    let vivo = true;
    chamar('/fidelidade').then(d => { if (vivo) setRegras(lerFidelidade(d)); }).catch(nada)
      .finally(() => { if (vivo) setCarregando(false); });
    return () => { vivo = false; };
  }, []);

  const esquecerSessao = useCallback(() => {
    apagarSessao();
    setToken(null); setConta(null); setRecompensa(null);
  }, []);
  const encerrar = useCallback((antigo) => { chamar('/pontos/sair', { corpo: {}, token: antigo }).catch(nada); }, []);

  const recarregarConta = useCallback(async () => {
    if (!tokenAtual.current) return;
    try {
      const dados = await chamar('/pontos/eu', { token: tokenAtual.current });
      if (Number.isFinite(dados.saldo)) setConta(dados);
    }
    catch (e) { if (e.status === 401 || e.status === 403) esquecerSessao(); /* sem rede: mantém o último saldo */ }
  }, [esquecerSessao]);

  useEffect(() => { if (regras.pontos_ativo && token) recarregarConta(); }, [regras.pontos_ativo, token, recarregarConta]);

  // "Esquecer meus dados neste aparelho" também sai da conta de pontos.
  useEffect(() => aoMudar(() => {
    if (tokenAtual.current && !lerSessao()) { encerrar(tokenAtual.current); esquecerSessao(); }
  }), [encerrar, esquecerSessao]);

  const abrirSessao = useCallback((d) => {
    guardarSessao(d.token);
    setToken(d.token);
    setConta({ telefone_mascarado: d.telefone_mascarado, nome: d.nome, saldo: d.saldo, confirmada: d.confirmada, extrato: [] });
  }, []);

  const valor = useMemo(() => ({
    ...regras, carregando, conta: regras.pontos_ativo ? conta : null, token,
    cupom: regras.cupons_ativo ? cupom : null, setCupom,
    recompensa: regras.pontos_ativo && conta ? recompensa : null, setRecompensa,
    entrar: async (telefone, pin) => abrirSessao(await chamar('/pontos/entrar', { corpo: { telefone, pin } })),
    cadastrar: async (corpo) => abrirSessao(await chamar('/pontos/cadastro', { corpo })),
    criarConta: async (corpo) => abrirSessao(await chamar('/pontos/conta', { corpo })),
    sair: () => { const antigo = tokenAtual.current; esquecerSessao(); if (antigo) encerrar(antigo); },
    recarregarConta,
  }), [regras, carregando, conta, token, cupom, recompensa, abrirSessao, encerrar, esquecerSessao, recarregarConta]);
  return <Ctx.Provider value={valor}>{children}</Ctx.Provider>;
}

export const useFidelidade = () => useContext(Ctx);
