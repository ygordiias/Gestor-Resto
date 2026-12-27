// O Voltar do celular fecha a folha aberta em vez de sair da tela: abrir cria um passo no histórico
// (mesmo endereço) e fechar pelo X, por Esc ou por "Adicionar" desfaz esse passo.
import { useEffect, useRef } from 'react';

export function useVoltarFecha(fechar) {
  const atual = useRef(fechar);
  atual.current = fechar;
  useEffect(() => {
    window.history.pushState({ ...(window.history.state || {}), folha: true }, '');
    let voltou = false;
    const aoVoltar = () => { voltou = true; atual.current(); };
    window.addEventListener('popstate', aoVoltar);
    return () => {
      window.removeEventListener('popstate', aoVoltar);
      if (!voltou && window.history.state?.folha) window.history.back();
    };
  }, []);
}
