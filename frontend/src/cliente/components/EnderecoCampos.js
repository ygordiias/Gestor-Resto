// Endereço da entrega: a rua (ou o CEP) acha o bairro e a taxa; o cliente digita só número e complemento.
// Sem ViaCEP, tudo continua funcionando à mão. A taxa e o bairro são conferidos no servidor.
import React, { useEffect, useRef, useState } from 'react';
import { money } from '../escolhas';
import { AVISO_BAIRRO_FORA, BAIRRO_FORA } from '../sacola';
import { acharBairro } from '../bairros';
import { buscarCep, buscarRua, CIDADE, formatarCep, separarNumero, soCep, termoDaRua } from '../viaCep';

const PAUSA_MS = 400;
const FALHOU = 'A busca do endereço não respondeu. Preencha à mão, por favor.';

export default function EnderecoCampos({ form, zones, onMudar, retiradaDisponivel, onRetirar }) {
  const [busca, setBusca] = useState(null); // { rua } ou { cep }: só o que a pessoa digitou, nunca o que foi preenchido
  const [sugestoes, setSugestoes] = useState([]);
  const [aviso, setAviso] = useState('');
  const [bairro, setBairro] = useState(null); // { nome, duvida } que veio do CEP e não casou com a lista
  const numero = useRef(null);
  const atual = useRef(form);
  atual.current = form;

  const usar = (e) => {
    const { zona, duvida } = acharBairro(e.bairro, zones);
    const digitado = separarNumero(atual.current.address);
    setSugestoes([]);
    setBusca(null);
    setAviso('');
    setBairro(zona || !e.bairro ? null : { nome: e.bairro, duvida });
    onMudar({
      ...(e.rua ? { address: e.rua, number: atual.current.number || (soCep(atual.current.address) ? '' : digitado.numero) } : {}),
      cep: e.cep,
      delivery_zone_id: zona ? zona.id : e.bairro && !duvida ? BAIRRO_FORA : '',
    });
    if (e.rua) numero.current?.focus();
  };

  useEffect(() => {
    if (!busca) return undefined;
    let vivo = true;
    const relogio = setTimeout(async () => {
      try {
        if (busca.cep) {
          const e = await buscarCep(busca.cep);
          if (!vivo) return;
          if (!e) setAviso('Não achamos esse CEP. Confira ou digite o nome da rua.');
          else if (e.cidade !== CIDADE) setAviso(`Esse CEP é de ${e.cidade}/${e.uf}. Entregamos só em ${CIDADE}.`);
          else usar(e);
        } else {
          const lista = await buscarRua(busca.rua);
          if (!vivo) return;
          setSugestoes(lista);
          setAviso(lista.length ? '' : 'Não achamos essa rua. Confira o nome ou escolha o bairro na lista.');
        }
      } catch (_) {
        if (vivo) { setSugestoes([]); setAviso(FALHOU); }
      }
    }, PAUSA_MS);
    return () => { vivo = false; clearTimeout(relogio); };
  }, [busca]); // eslint-disable-line react-hooks/exhaustive-deps

  // Rua ou CEP novos: o número, o CEP e o bairro do endereço anterior não valem mais.
  const recomecar = () => { setSugestoes([]); setAviso(''); setBairro(null); };
  const veioDaBusca = form.cep.length === 9;
  const digitarRua = (texto) => {
    const cep = soCep(texto);
    recomecar();
    onMudar({ address: texto, ...(veioDaBusca ? { number: '', cep: '', delivery_zone_id: '' } : {}) });
    setBusca(cep.length === 8 ? { cep } : !cep && termoDaRua(texto) ? { rua: texto } : null);
  };
  const digitarCep = (texto) => {
    const cep = formatarCep(texto);
    recomecar();
    onMudar({ cep, ...(veioDaBusca ? { number: '', delivery_zone_id: '' } : {}) });
    setBusca(cep.length === 9 ? { cep: cep.replace('-', '') } : null);
  };
  const bairroFora = form.delivery_zone_id === BAIRRO_FORA;

  return (
    <>
      <div className="loja-endereco-rua">
        <label className="loja-campo">Rua ou CEP
          <input className="loja-input" autoComplete="off" placeholder="Digite o nome da rua" value={form.address}
            onChange={(e) => digitarRua(e.target.value)} data-testid="input-address"
            onKeyDown={(e) => { if (e.key === 'Escape') setSugestoes([]); }} aria-describedby="endereco-aviso" />
        </label>
        {sugestoes.length > 0 && (
          <ul className="loja-sugestoes" aria-label="Ruas encontradas" data-testid="sugestoes">
            {sugestoes.map((s) => (
              <li key={s.cep}>
                <button type="button" onClick={() => usar(s)} data-testid={`sugestao-${s.cep}`}>
                  <strong>{s.rua}</strong>
                  <span>{[s.bairro, s.cep].filter(Boolean).join(' — ')}{s.trecho && ` (${s.trecho})`}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <p id="endereco-aviso" className={aviso ? 'loja-ajuda' : 'loja-so-leitor'} role="status" data-testid="endereco-aviso">
        {aviso || (sugestoes.length ? `${sugestoes.length} ruas encontradas. Toque na sua.` : '')}
      </p>
      <div className="loja-endereco-dupla">
        <label className="loja-campo">Número
          <input ref={numero} className="loja-input" autoComplete="off" placeholder="Ex.: 120" value={form.number}
            onChange={(e) => onMudar({ number: e.target.value })} data-testid="input-number" />
        </label>
        <label className="loja-campo">CEP (se souber)
          <input className="loja-input" inputMode="numeric" autoComplete="postal-code" placeholder="13560-000" value={form.cep}
            onChange={(e) => digitarCep(e.target.value)} data-testid="input-cep" />
        </label>
      </div>
      <label className="loja-campo">Bairro
        <select className="loja-input" value={form.delivery_zone_id} data-testid="input-zone"
          onChange={(e) => { setBairro(null); onMudar({ delivery_zone_id: e.target.value }); }}>
          <option value="">Escolha o bairro</option>
          {zones.map((z) => <option key={z.id} value={z.id}>{z.name} · entrega {money(z.fee)}</option>)}
          <option value={BAIRRO_FORA}>Meu bairro não está na lista</option>
        </select>
      </label>
      {bairro?.duvida && !form.delivery_zone_id && (
        <p className="loja-ajuda" role="status" data-testid="bairro-duvida">Há mais de um bairro parecido com {bairro.nome}. Escolha o seu na lista.</p>
      )}
      {bairroFora && (
        <div className="loja-sacola-aviso" role="status" data-testid="bairro-fora">
          <p>
            <strong>{bairro ? `Não entregamos em ${bairro.nome} ainda.` : `${AVISO_BAIRRO_FORA}.`}</strong>
            {bairro && ' Se ele está na lista com outro nome, escolha acima.'}
            {retiradaDisponivel && ' Você pode retirar o pedido no balcão.'}
          </p>
          {retiradaDisponivel && (
            <button type="button" className="loja-link" onClick={onRetirar} data-testid="bairro-fora-retirada">Retirar no balcão</button>
          )}
        </div>
      )}
    </>
  );
}
