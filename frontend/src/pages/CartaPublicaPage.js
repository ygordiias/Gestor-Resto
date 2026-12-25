// Página pública da "Carta aos de EMAÚS": é o que o cliente vê ao ler o QR da carta.
// Rota: /carta/:codigo (sem login). Só consulta: não pede dados e não resgata.
// Uso: <Route path="/carta/:codigo" element={<CartaPublicaPage api={api} />} />
import React, { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";

// Textos copiados de conteudo/carta.json. Se mudarem lá, mude aqui também.
const CARTA = {
  saudacao: "A você, que hoje reparte o pão conosco: paz e alegria!",
  corpo:
    "Neste Natal, agradecemos por sua presença à nossa mesa, de perto ou de longe. Que a paz de Cristo encha sua casa.",
  // Última frase do corpo: só aparece enquanto a carta ainda pode ser usada.
  promessa: "Esta carta guarda um brinde para você.",
  versiculo: "Vós outros sois nossa carta, escrita em nossos corações",
  // Sem o "(Almeida, ed. 1848)" do JSON, porque a linha da tradução logo abaixo já diz isso.
  referencia: "2 Coríntios 3:2",
  traducao: "João Ferreira de Almeida, edição de 1848",
  assinatura: "Com carinho, a família EMAÚS",
};

const WHATSAPP = "5516976048683";
const WHATSAPP_VISIVEL = "(16) 97604-8683";
const TEMPO_LIMITE_MS = 15000;
const RECONSULTAR_APOS_MS = 60000;

// "podeUsar" decide se as instruções de retirada aparecem.
const ESTADOS = {
  carregando: {
    icone: "carta",
    palavra: "Abrindo sua carta",
    texto: "Só um instante.",
  },
  aguardando: {
    icone: "ampulheta",
    palavra: "Aguardando",
    texto: "Guarde sua carta: retire de 25 de dezembro a 15 de janeiro.",
    podeUsar: true,
  },
  valida: {
    icone: "certo",
    palavra: "Válida",
    texto: "Traga esta carta à loja até 15 de janeiro e retire seu drink. Já está valendo!",
    podeUsar: true,
  },
  usada: {
    icone: "carimbo",
    palavra: "Já usada",
    texto: "O drink desta carta já foi retirado. Se não foi você, fale com a gente.",
  },
  anulada: {
    icone: "proibido",
    palavra: "Anulada",
    texto: "Esta carta foi cancelada e não vale mais. Se tiver dúvida, fale com a gente.",
  },
  encerrada: {
    icone: "calendario",
    palavra: "Encerrada",
    texto: "O prazo para retirar o drink terminou em 15 de janeiro de 2027.",
  },
  nao_encontrada: {
    icone: "lupa",
    palavra: "Não encontrada",
    texto:
      "Não achamos nenhuma carta com este código. Leia o QR de novo ou fale com a gente, com a carta em mãos.",
  },
  sem_conexao: {
    icone: "semSinal",
    palavra: "Sem conexão",
    texto: "Não conseguimos consultar sua carta. Verifique a internet e tente de novo.",
    tentar: true,
  },
  indisponivel: {
    icone: "alerta",
    palavra: "Consulta indisponível",
    texto: "Nosso sistema não respondeu agora. Sua carta não foi alterada. Tente de novo em instantes.",
    tentar: true,
  },
};

const STATUS_DA_API = ["aguardando", "valida", "usada", "anulada", "encerrada"];

function normalizarCodigo(valor) {
  return String(valor || "")
    .toUpperCase()
    .replace(/[^0-9A-Z]/g, "")
    .replace(/O/g, "0")
    .replace(/[IL]/g, "1");
}

function linkWhatsApp(numero) {
  const qual = numero ? `a carta nº ${numero}` : "uma carta";
  const mensagem = `Olá, EMAÚS! Estou com ${qual} da "Carta aos de EMAÚS" e gostaria de tirar uma dúvida.`;
  return `https://wa.me/${WHATSAPP}?text=${encodeURIComponent(mensagem)}`;
}

const DESENHOS = {
  carta: (
    <>
      <rect x="3" y="5" width="18" height="14" rx="1.5" />
      <path d="M3.5 6.5 12 13l8.5-6.5" />
    </>
  ),
  ampulheta: (
    <>
      <path d="M6 3h12M6 21h12M7.5 3v3.5L12 12l4.5-5.5V3M7.5 21v-3.5L12 12l4.5 5.5V21" />
      <path d="M10 19h4" />
    </>
  ),
  certo: <path d="m4.5 12.5 5 5 10-11" strokeWidth="2.6" />,
  carimbo: <path d="m1.5 12.5 4.5 4.5 8.5-9.5M10.5 15.5 12 17l9.5-10.5" strokeWidth="2.2" />,
  proibido: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m5.7 5.7 12.6 12.6" />
    </>
  ),
  calendario: (
    <>
      <rect x="3.5" y="5" width="17" height="15.5" rx="1.5" />
      <path d="M3.5 9.5h17M8 3v4M16 3v4M9.5 12.5l5 5M14.5 12.5l-5 5" />
    </>
  ),
  lupa: (
    <>
      <circle cx="10.5" cy="10.5" r="7" />
      <path d="m16 16 5 5M8.5 9a2 2 0 1 1 2.8 1.8c-.6.3-.8.7-.8 1.2M10.5 14v.01" />
    </>
  ),
  semSinal: (
    <>
      <path d="M2.5 9a14 14 0 0 1 19 0M6 12.8a9 9 0 0 1 12 0M9.3 16.3a4 4 0 0 1 5.4 0M12 19.8v.01" />
      <path d="M4 3l16 18" />
    </>
  ),
  alerta: (
    <>
      <path d="M12 3.5 2.5 20h19L12 3.5Z" />
      <path d="M12 10v4.5M12 17.3v.01" />
    </>
  ),
};

function Icone({ nome, className }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {DESENHOS[nome]}
    </svg>
  );
}

// Cores e fontes ficam aqui para não depender do tema do Tailwind do projeto.
// Só fontes que já existem no aparelho: nada é baixado.
const ESTILO = `
.cem-fundo {
  background: radial-gradient(120% 60% at 50% 0%, #4a3211 0%, #24170a 60%, #1a1007 100%) #1a1007;
  color: #2e1f08;
  font-family: "Iowan Old Style", "Palatino Linotype", Palatino, "Noto Serif", Georgia, "Times New Roman", serif;
  min-height: 100vh;
  min-height: 100svh;
}
.cem-moldura {
  background: linear-gradient(135deg, #8a5f14 0%, #f3d98b 22%, #b98a2b 45%, #fbeab0 62%, #9a6c1a 82%, #e9c76d 100%);
  padding: 6px;
  box-shadow: 0 18px 40px rgba(0, 0, 0, .45);
}
.cem-papel {
  background: linear-gradient(170deg, #fdf3cf 0%, #f6e2a6 100%);
  outline: 1px solid #8a6217;
  outline-offset: -8px;
}
.cem-manuscrita {
  font-family: "Snell Roundhand", "Apple Chancery", "Dancing Script", "Segoe Script", "URW Chancery L", "Palatino Linotype", Palatino, Georgia, serif;
  font-style: italic;
}
.cem-nome { letter-spacing: .14em; margin-right: -.14em; }
.cem-suave { color: #5a4010; }
.cem-fio { height: 1px; background: linear-gradient(90deg, transparent, #8a6217 20%, #8a6217 80%, transparent); }
.cem-estado { background: #2e1f08; color: #ffeebb; border: 2px solid #2e1f08; }
.cem-estado--parada { background: #fffaf0; color: #2e1f08; border-style: dashed; border-color: #5a4010; }
.cem-lista { border-left: 3px solid #8a6217; }
.cem-botao {
  display: flex; align-items: center; justify-content: center;
  width: 100%; min-height: 52px; padding: 10px 16px;
  background: #2e1f08; color: #ffeebb; border: 2px solid #2e1f08;
  text-align: center; text-decoration: none; cursor: pointer;
  font: inherit; font-weight: 700; font-size: 1.0625rem; line-height: 1.3;
}
.cem-botao--claro { background: #ffeebb; color: #2e1f08; border-color: #ffeebb; }
.cem-botao:active { transform: translateY(1px); }
.cem-botao:focus-visible { outline: 3px solid #1d4ed8; outline-offset: 3px; }
.cem-espera { animation: cem-pulsar 1.6s ease-in-out infinite; }
@keyframes cem-pulsar { 50% { opacity: .45; } }
@media (prefers-reduced-motion: reduce) {
  .cem-espera { animation: none; }
  .cem-botao:active { transform: none; }
}
`;

export default function CartaPublicaPage({ api }) {
  const { codigo } = useParams();
  const codigoLimpo = normalizarCodigo(codigo);
  const [estado, setEstado] = useState("carregando");
  const [numero, setNumero] = useState(null);
  const pedidoAtual = useRef(null);
  const ultimaConsulta = useRef(0);

  const consultar = useCallback(async () => {
    if (pedidoAtual.current) pedidoAtual.current.abort();
    const controle = new AbortController();
    pedidoAtual.current = controle;
    ultimaConsulta.current = Date.now();
    setNumero(null);

    if (codigoLimpo.length !== 12) {
      setEstado("nao_encontrada");
      return;
    }

    setEstado("carregando");
    try {
      const { data } = await api.get(`/public/cartas/${codigoLimpo}`, {
        signal: controle.signal,
        timeout: TEMPO_LIMITE_MS,
      });
      if (controle.signal.aborted) return;
      if (data && STATUS_DA_API.includes(data.status)) {
        setNumero(data.numero ? String(data.numero).padStart(3, "0") : null);
        setEstado(data.status);
      } else {
        setEstado("indisponivel");
      }
    } catch (erro) {
      if (controle.signal.aborted) return;
      const resposta = erro && erro.response;
      const detalhe = resposta && resposta.data && resposta.data.detail;
      if (!resposta) {
        setEstado("sem_conexao");
      } else if (resposta.status === 404 && detalhe && detalhe.codigo === "CARTA_NAO_EXISTE") {
        setEstado("nao_encontrada");
      } else {
        // Um 404 sem esse código é rota fora do ar: não dizer ao cliente que a carta não existe.
        setEstado("indisponivel");
      }
    }
  }, [api, codigoLimpo]);

  useEffect(() => {
    consultar();
    return () => {
      if (pedidoAtual.current) pedidoAtual.current.abort();
    };
  }, [consultar]);

  // Quem deixa a aba aberta em dezembro e volta em janeiro precisa ver o estado novo.
  useEffect(() => {
    const aoVoltar = () => {
      if (
        document.visibilityState === "visible" &&
        Date.now() - ultimaConsulta.current > RECONSULTAR_APOS_MS
      ) {
        consultar();
      }
    };
    document.addEventListener("visibilitychange", aoVoltar);
    return () => document.removeEventListener("visibilitychange", aoVoltar);
  }, [consultar]);

  useEffect(() => {
    const anterior = document.title;
    document.title = "Carta aos de EMAÚS";
    return () => {
      document.title = anterior;
    };
  }, []);

  const info = ESTADOS[estado];
  const carregando = estado === "carregando";
  const destaque = info.podeUsar || carregando;

  return (
    <div className="cem-fundo px-3 py-5" lang="pt-BR">
      <style>{ESTILO}</style>
      <main className="cem-moldura mx-auto w-full max-w-md">
        <div className="cem-papel px-6 pb-8 pt-7">
          <header className="text-center">
            <h1 className="leading-none">
              <span className="cem-manuscrita block text-3xl">Carta aos de</span>{" "}
              <span className="cem-nome mt-2 block text-4xl font-bold">EMAÚS</span>
            </h1>
            {numero && (
              <p className="cem-suave mt-3 text-lg">
                Carta nº <strong className="font-bold tabular-nums">{numero}</strong>
              </p>
            )}
          </header>

          <section
            role="status"
            data-estado={estado}
            className={`cem-estado mt-5 px-4 py-4 text-center ${destaque ? "" : "cem-estado--parada"}`}
          >
            <Icone
              nome={info.icone}
              className={`mx-auto h-12 w-12 ${carregando ? "cem-espera" : ""}`}
            />
            <p className="mt-2 text-3xl font-bold leading-tight">{info.palavra}</p>
            <p className="mt-2 text-lg leading-snug">{info.texto}</p>
          </section>

          {info.tentar && (
            <button type="button" onClick={consultar} className="cem-botao mt-4">
              Tentar de novo
            </button>
          )}

          {info.podeUsar && (
            <section className="cem-lista mt-6 pl-4">
              <h2 className="text-xl font-bold leading-snug">Vale 1 drink sem álcool</h2>
              {/* As cartas foram impressas com "1 a 15 de janeiro"; o prazo foi antecipado depois. */}
              <p className="mt-2 text-lg font-bold leading-snug">
                O papel diz janeiro, mas adiantamos o presente: sua carta vale desde 25 de dezembro!
              </p>
              <ul className="mt-2 space-y-2 text-lg leading-snug">
                <li>Retire na loja, de 25 de dezembro de 2026 a 15 de janeiro de 2027.</li>
                <li>Traga a carta original, em papel. Foto ou cópia não vale.</li>
                <li>É 1 drink por CPF, mesmo com mais de uma carta.</li>
                <li>O CPF é pedido só na loja. Esta página não pede nenhum dado seu.</li>
              </ul>
            </section>
          )}

          <div className="cem-fio mt-7" />

          <section className="mt-6 text-lg leading-relaxed">
            <p className="cem-manuscrita text-2xl leading-snug">{CARTA.saudacao}</p>
            <p className="mt-4">
              {CARTA.corpo}
              {info.podeUsar && ` ${CARTA.promessa}`}
            </p>
          </section>

          <figure className="mt-7 text-center">
            <blockquote className="cem-manuscrita text-2xl leading-snug">
              “{CARTA.versiculo}”
            </blockquote>
            <figcaption className="cem-suave mt-3 text-base">
              <strong className="font-bold">{CARTA.referencia}</strong>
              <br />
              {CARTA.traducao}
            </figcaption>
          </figure>

          <p className="cem-manuscrita mt-7 text-right text-xl">{CARTA.assinatura}</p>
        </div>
      </main>

      <footer className="mx-auto mt-5 w-full max-w-md space-y-3 px-1 pb-4">
        <a className="cem-botao cem-botao--claro" href="/pedir">
          <span>
            Peça pelo site
            <span className="block text-base font-normal">Escolha seu lanche no cardápio do EMAÚS.</span>
          </span>
        </a>
        <a
          className="cem-botao cem-botao--claro"
          href={linkWhatsApp(numero)}
          target="_blank"
          rel="noopener noreferrer"
        >
          <span>
            Falar no WhatsApp
            <span className="block text-base font-normal">{WHATSAPP_VISIVEL}</span>
          </span>
        </a>
      </footer>
    </div>
  );
}
