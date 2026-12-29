import React, { createContext, useContext, useState, useEffect } from 'react';
import { authAPI, devicesAPI } from '../lib/api';
import socketService from '../lib/socket';
import { codigoDoAparelho, marcarPinObrigatorio, semPin } from '../lib/autorizacao';
import { REFRESH_KEY, aoAtivarEmOutraJanela, clearSession, naPaginaDoCliente, paginaDeEntrada, saveSession, startAutoRefresh } from '../lib/session';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const token = localStorage.getItem('token');
    const savedUser = localStorage.getItem('user');
    
    if (token && savedUser) {
      setUser(JSON.parse(savedUser));
      // Validate token
      authAPI.getMe()
        .then((response) => {
          setUser(response.data);
          localStorage.setItem('user', JSON.stringify(response.data));
        })
        .catch((err) => {
          // Só desloga se o backend respondeu com 401/403 (token inválido).
          // Em erro de rede/servidor caído, mantém a sessão do localStorage
          // para evitar tela branca / logout indevido quando a API está fora.
          const status = err?.response?.status;
          // Aparelho fixo: o 401 já passou pela renovação (lib/api.js), que só
          // apaga a sessão se o servidor recusar o aparelho.
          const aparelho = JSON.parse(savedUser)?.is_device;
          if (aparelho ? !localStorage.getItem('token') : status === 401 || status === 403) {
            logout();
          } else {
            console.warn('[auth] getMe falhou (mantendo sessão local):', err?.message);
          }
        })
        .finally(() => {
          setLoading(false);
        });
    } else {
      setLoading(false);
    }
  }, []);

  // PR 3: quando o gerente muda as telas da pessoa, o servidor derruba o tempo real dela.
  // Ao reconectar, relê a conta: o menu e as telas passam a seguir os códigos novos.
  const logado = !!user;
  useEffect(() => {
    if (!logado) return undefined;
    let primeira = true;
    return socketService.onConnect(() => {
      if (primeira) { primeira = false; return; } // a primeira conexão já vem com a conta lida
      authAPI.getMe().then(({ data }) => {
        setUser((atual) => {
          if (!atual || JSON.stringify(atual.codigos) === JSON.stringify(data.codigos)) return atual;
          try { localStorage.setItem('user', JSON.stringify(data)); } catch (_) { /* sem storage */ }
          return data;
        });
      }).catch(() => {});
    });
  }, [logado]);

  // Renova a sessão antes de vencer enquanto a tela estiver aberta (todos os perfis).
  useEffect(() => {
    if (!user) return undefined;
    return startAutoRefresh({
      onExpired: () => {
        const destino = paginaDeEntrada();
        setUser(null);
        if (window.location.pathname !== destino.split('?')[0] && !naPaginaDoCliente()) window.location.href = destino;
      },
    });
  }, [user]);

  // Outra janela deste navegador ativou um aparelho fixo: a sessão é uma só, então
  // esta vira a tela do aparelho também. Sem isso, a aba do superadmin seguia aberta
  // mas mandava tudo como o aparelho, e "Desconectar" dava 403. Havendo uma pessoa
  // aqui, recarrega: o tempo real também precisa trocar de sessão.
  const pessoaAqui = !!user && !user.is_device;
  useEffect(() => aoAtivarEmOutraJanela((aparelho) => {
    if (pessoaAqui && !naPaginaDoCliente()) window.location.href = '/';
    else setUser(aparelho);
  }), [pessoaAqui]);

  // `usuario`: usuário curto (ana.emaus) ou e-mail; o backend não diferencia maiúsculas.
  const login = async (usuario, password) => {
    const response = await authAPI.login({ login: usuario.trim(), password });
    const { user: userData } = response.data;
    // Todos os perfis recebem refresh_token: a sessão se renova sozinha.
    saveSession(response.data);
    // Admin sem PIN é obrigado a criar um ao entrar (components/PinAdmin.js).
    marcarPinObrigatorio(semPin(userData));
    setUser(userData);

    return userData;
  };

  // Aparelho fixo: o código de uso único que o superadmin gerou vira a sessão do tablet.
  const ativarAparelho = async (codigo) => {
    const response = await devicesAPI.activate(codigo);
    saveSession(response.data);
    setUser(response.data.user);
    return response.data.user;
  };

  // Aparelho fixo sai pela própria tela, com o PIN de um administrador.
  const sairDoAparelho = async (pin) => {
    await devicesAPI.leave(pin, codigoDoAparelho());
    clearSession();
    setUser(null);
  };

  const logout = () => {
    let refreshToken = null;
    try { refreshToken = localStorage.getItem(REFRESH_KEY); } catch (_) { /* sem storage */ }
    if (refreshToken) authAPI.logout(refreshToken).catch(() => {});
    clearSession();
    setUser(null);
  };

  const updateUser = (patch) => setUser((atual) => {
    if (!atual) return atual;
    const novo = { ...atual, ...patch };
    try { localStorage.setItem('user', JSON.stringify(novo)); } catch (_) { /* sem storage */ }
    return novo;
  });

  return (
    <AuthContext.Provider value={{ user, loading, login, ativarAparelho, sairDoAparelho, logout, updateUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
