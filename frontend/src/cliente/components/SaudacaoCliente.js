// Topo do cardápio: "Olá, Ana" + endereço/bairro salvos neste aparelho (sem dados, não aparece).
import React, { useEffect, useState } from 'react';
import { aoMudar, enderecoResumo, esquecerDados, ESQUECER_TEXTO, lerDados, primeiroNome } from '../dadosCliente';
import { useLojaConfig } from '../LojaConfig';

export default function SaudacaoCliente() {
  const config = useLojaConfig();
  const [dados, setDados] = useState(() => lerDados());
  useEffect(() => aoMudar(setDados), []);
  if (!dados?.customer_name) return null;
  const endereco = enderecoResumo(dados, config?.delivery_zones);
  return (
    <div className="loja-saudacao" data-testid="saudacao">
      <div className="loja-saudacao-texto">
        <span className="loja-saudacao-ola">Olá, {primeiroNome(dados.customer_name)}</span>
        {endereco && <span className="loja-saudacao-endereco" data-testid="saudacao-endereco">{endereco}</span>}
      </div>
      <button type="button" className="loja-link loja-link-suave" onClick={esquecerDados}
        data-testid="esquecer-topo">{ESQUECER_TEXTO}</button>
    </div>
  );
}
