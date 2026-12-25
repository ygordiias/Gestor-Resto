// Carta aos de EMAÚS: tela da equipe (rota /cartas)
// Props: api (instância axios, baseURL já com /api) e usuario (objeto com `role`).
// Dependência extra: jsqr.
//
// Privacidade: CPF, telefone e nome ficam só na memória desta tela, durante o atendimento.
// Não vai para localStorage, URL nem console.
import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import jsQR from "jsqr";
import { MSG_INVALIDO, formatarTelefone, telefoneValido } from "../lib/telefone";

const PERFIS_EQUIPE = ["superadmin", "admin", "cashier", "waiter", "bar"];
const PERFIS_GERENTE = ["superadmin", "admin"];
const TOTAL_PADRAO = 300;
const ESPERA_MS = 15000;

/* ------------------------------------------------------------------ */
/* Funções puras                                                       */
/* ------------------------------------------------------------------ */

const soDigitos = (texto) => String(texto || "").replace(/\D/g, "");
const tresCasas = (numero) => String(numero ?? "").padStart(3, "0");

const normalizarCodigo = (texto) =>
  String(texto || "")
    .toUpperCase()
    .replace(/[^0-9A-Z]/g, "")
    .replace(/O/g, "0")
    .replace(/[IL]/g, "1");

const codigoCompleto = (codigo) => /^[0-9A-HJKMNP-TV-Z]{12}$/.test(codigo);
const formatarCodigo = (codigo) => (codigo.match(/.{1,4}/g) || []).join("-");

// Aceita o endereço inteiro do QR (/carta/CODIGO ou ?codigo=CODIGO) ou só o código.
// Devolve null quando o texto não é de uma carta (ex.: QR do cardápio ou do Wi-Fi).
function extrairCodigo(texto) {
  const bruto = String(texto || "").trim();
  const achado =
    bruto.match(/\/carta\/([^/?#\s]+)/i) || bruto.match(/[?&]codigo=([^&#\s]+)/i);
  let candidato = bruto;
  if (achado) {
    try {
      candidato = decodeURIComponent(achado[1]);
    } catch {
      candidato = achado[1];
    }
  } else if (/[/:?=]/.test(bruto)) {
    return null;
  }
  const codigo = normalizarCodigo(candidato);
  return codigoCompleto(codigo) ? codigo : null;
}

function formatarCpf(digitos) {
  const d = digitos.slice(0, 11);
  let saida = d.slice(0, 3);
  if (d.length > 3) saida += "." + d.slice(3, 6);
  if (d.length > 6) saida += "." + d.slice(6, 9);
  if (d.length > 9) saida += "-" + d.slice(9);
  return saida;
}

function cpfValido(digitos) {
  if (!/^\d{11}$/.test(digitos) || /^(\d)\1{10}$/.test(digitos)) return false;
  const verificador = (tamanho) => {
    let soma = 0;
    for (let i = 0; i < tamanho; i += 1) soma += Number(digitos[i]) * (tamanho + 1 - i);
    return ((soma * 10) % 11) % 10;
  };
  return verificador(9) === Number(digitos[9]) && verificador(10) === Number(digitos[10]);
}

// Mesmo formato que o servidor devolve: ***.456.789-**
const mascararCpf = (d) => `***.${d.slice(3, 6)}.${d.slice(6, 9)}-**`;

function formatarQuando(valor, planilha = false) {
  if (!valor) return "";
  let texto = String(valor);
  // O servidor grava em UTC; sem fuso no texto, o navegador leria como hora local.
  if (/T\d/.test(texto) && !/(Z|[+-]\d{2}:?\d{2})$/i.test(texto)) texto += "Z";
  const data = new Date(texto);
  if (Number.isNaN(data.getTime())) return "";
  return data
    .toLocaleString("pt-BR", {
      timeZone: "America/Sao_Paulo",
      day: "2-digit",
      month: "2-digit",
      ...(planilha ? { year: "numeric" } : {}),
      hour: "2-digit",
      minute: "2-digit",
    })
    .replace(",", planilha ? "" : " às");
}

// Contato opcional do cliente. Só sai do celular se ele aceitar receber promoções.
const CONTATO_VAZIO = { telefone: "", nome: "", aceita: false };
const contatoAceito = (contato) => contato.aceita && contato.telefone !== "";
const contatoInvalido = (contato) =>
  contatoAceito(contato) && !telefoneValido(contato.telefone) ? MSG_INVALIDO : "";
const corpoContato = (contato) => {
  if (!contatoAceito(contato)) return {};
  const nome = contato.nome.trim();
  return { telefone: contato.telefone, aceita_contato: true, ...(nome ? { nome } : {}) };
};
const notaContato = (contato, data) => {
  if (data?.contato_salvo === true) return { icone: "certo", texto: "Contato salvo" };
  return contatoAceito(contato) ? { icone: "espera", texto: "O contato não foi salvo" } : null;
};

const com55 = (telefone) => {
  const d = soDigitos(telefone);
  return d.length > 11 ? d : `55${d}`;
};

// Planilha: texto que começa com = + - @ viraria fórmula; separador no nome criaria outra célula.
const celulaCsv = (valor) => {
  const texto = String(valor ?? "").replace(/[\s,;]+/g, " ").trim();
  return `"${(/^[=+\-@＝＋－＠]/.test(texto) ? `'${texto}` : texto).replace(/"/g, '""')}"`;
};
const montarCsv = (contatos) =>
  "\uFEFF" +
  [
    ["nome", "telefone", "origem", "data"],
    ...contatos.map((c) => [c.nome, com55(c.telefone), c.origem, formatarQuando(c.aceito_em, true)]),
  ]
    .map((linha) => linha.map(celulaCsv).join(";"))
    .join("\r\n");

const diaMes = (iso) => {
  const partes = String(iso || "").match(/^\d{4}-(\d{2})-(\d{2})/);
  return partes ? `${partes[2]}/${partes[1]}` : "";
};

// Traduz a falha da api. `incerto` = não dá para saber se o servidor gravou.
function lerErro(erro) {
  const status = erro?.response?.status;
  const detalhe = erro?.response?.data?.detail;
  const codigo = detalhe && typeof detalhe === "object" ? detalhe.codigo : undefined;
  const mensagem = detalhe && typeof detalhe === "object" ? detalhe.mensagem : undefined;
  return {
    status,
    codigo,
    mensagem,
    incerto: !status || status >= 500 || status === 408,
  };
}

function vibrar(padrao) {
  try {
    navigator.vibrate?.(padrao);
  } catch {
    /* aparelho sem vibração */
  }
}

/* ------------------------------------------------------------------ */
/* Ícones (forma diferente para cada estado, nunca só cor)             */
/* ------------------------------------------------------------------ */

function Icone({ nome, className = "h-6 w-6" }) {
  const desenhos = {
    certo: <path d="M4 12.5l5.5 5.5L20 6.5" />,
    errado: <path d="M5.5 5.5l13 13M18.5 5.5l-13 13" />,
    espera: <path d="M12 4v10M12 19.5v.01" />,
    camera: (
      <>
        <path d="M4 8V5a1 1 0 011-1h3M16 4h3a1 1 0 011 1v3M20 16v3a1 1 0 01-1 1h-3M8 20H5a1 1 0 01-1-1v-3" />
        <path d="M8 8h3v3H8zM13.5 8H16v2.5M8 13.5V16h2.5M13.5 13.5H16V16h-2.5z" />
      </>
    ),
  };
  const grosso = nome === "camera" ? 1.8 : 3.4;
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth={grosso}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {desenhos[nome]}
    </svg>
  );
}

const BOTAO =
  "flex min-h-[56px] w-full items-center justify-center gap-3 rounded-xl px-4 py-3 text-lg font-bold " +
  "focus:outline-none focus-visible:ring-4 focus-visible:ring-sky-500 disabled:cursor-not-allowed";
const BOTAO_ESCURO = `${BOTAO} bg-stone-900 text-white disabled:bg-stone-300 disabled:text-stone-600`;
const BOTAO_CLARO = `${BOTAO} border-2 border-stone-900 bg-white text-stone-900 disabled:border-stone-300 disabled:text-stone-500`;
const CAMPO =
  "block w-full rounded-xl border-2 border-stone-500 bg-white px-4 py-3 text-stone-900 placeholder-stone-400 " +
  "focus:border-stone-900 focus:outline-none focus:ring-4 focus:ring-sky-300 disabled:bg-stone-100";
const ROTULO = "mb-1 block text-base font-bold text-stone-900";

function Aviso({ tipo = "errado", children }) {
  if (!children) return null;
  return (
    <div
      role={tipo === "errado" ? "alert" : "status"}
      className="flex items-start gap-3 rounded-xl border-2 border-stone-900 bg-amber-100 p-3 text-base font-semibold text-stone-900"
    >
      <Icone nome={tipo === "certo" ? "certo" : "espera"} className="mt-0.5 h-5 w-5 shrink-0" />
      <div>{children}</div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Câmera: liga ao montar, desliga ao desmontar ou ao ler              */
/* ------------------------------------------------------------------ */

function Camera({ onTexto, onFalha }) {
  const videoRef = useRef(null);
  const trilhaRef = useRef(null);
  const chamadas = useRef({ onTexto, onFalha });
  chamadas.current = { onTexto, onFalha };
  const [pronta, setPronta] = useState(false);
  const [demorou, setDemorou] = useState(false);
  const [temLuz, setTemLuz] = useState(false);
  const [luz, setLuz] = useState(false);

  useEffect(() => {
    let vivo = true;
    let fluxo = null;
    let relogio = null;
    let dica = null;
    const tela = document.createElement("canvas");
    const pincel = tela.getContext("2d", { willReadFrequently: true });
    const video = videoRef.current;

    const desligar = () => {
      vivo = false;
      clearTimeout(relogio);
      clearTimeout(dica);
      if (fluxo) fluxo.getTracks().forEach((trilha) => trilha.stop());
      if (video) video.srcObject = null;
      trilhaRef.current = null;
    };

    const olhar = () => {
      if (!vivo) return;
      const largura = video.videoWidth;
      const altura = video.videoHeight;
      if (largura && altura && video.readyState >= 2) {
        // Lê só o quadrado central, o mesmo que aparece na tela.
        const lado = Math.min(largura, altura);
        const saida = Math.min(lado, 640);
        tela.width = saida;
        tela.height = saida;
        pincel.drawImage(
          video,
          (largura - lado) / 2,
          (altura - lado) / 2,
          lado,
          lado,
          0,
          0,
          saida,
          saida
        );
        const imagem = pincel.getImageData(0, 0, saida, saida);
        const lido = jsQR(imagem.data, saida, saida, { inversionAttempts: "dontInvert" });
        // onTexto devolve true quando aceitou a leitura: a câmera para na hora.
        if (lido?.data && chamadas.current.onTexto(lido.data)) {
          desligar();
          return;
        }
      }
      relogio = setTimeout(olhar, 120);
    };

    (async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        chamadas.current.onFalha("indisponivel");
        return;
      }
      try {
        const novo = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: {
            facingMode: { ideal: "environment" },
            width: { ideal: 1280 },
            height: { ideal: 720 },
          },
        });
        if (!vivo) {
          novo.getTracks().forEach((trilha) => trilha.stop());
          return;
        }
        fluxo = novo;
        const [trilha] = novo.getVideoTracks();
        trilhaRef.current = trilha;
        trilha.onended = () => vivo && chamadas.current.onFalha("caiu");
        setTemLuz(Boolean(trilha.getCapabilities?.().torch));
        video.srcObject = novo;
        await video.play();
        if (!vivo) return;
        setPronta(true);
        dica = setTimeout(() => setDemorou(true), 10000);
        olhar();
      } catch (erro) {
        if (!vivo) return;
        desligar();
        const negada = erro?.name === "NotAllowedError" || erro?.name === "SecurityError";
        chamadas.current.onFalha(negada ? "negada" : "indisponivel");
      }
    })();

    return desligar;
  }, []);

  const alternarLuz = async () => {
    try {
      await trilhaRef.current?.applyConstraints({ advanced: [{ torch: !luz }] });
      setLuz(!luz);
    } catch {
      setTemLuz(false);
    }
  };

  return (
    <div>
      <div className="relative mx-auto aspect-square w-full max-w-sm overflow-hidden rounded-2xl bg-stone-900">
        <video
          ref={videoRef}
          muted
          playsInline
          aria-label="Imagem da câmera"
          className="h-full w-full object-cover"
        />
        <div className="pointer-events-none absolute inset-10 rounded-2xl border-4 border-white" />
        {!pronta && (
          <p className="absolute inset-0 flex items-center justify-center bg-stone-900 p-6 text-center text-lg font-bold text-white">
            Abrindo a câmera. Se o celular perguntar, toque em Permitir.
          </p>
        )}
        {temLuz && (
          <button
            type="button"
            onClick={alternarLuz}
            className="absolute bottom-3 right-3 min-h-[48px] rounded-xl bg-white px-4 text-base font-bold text-stone-900"
          >
            {luz ? "Apagar luz" : "Acender luz"}
          </button>
        )}
      </div>
      <p className="mt-2 text-center text-base font-semibold text-stone-800" role="status">
        {demorou
          ? "Não leu ainda? Aproxime a carta, evite reflexo ou digite o código abaixo."
          : "Aponte para o QR da carta"}
      </p>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Tela cheia de resultado                                             */
/* ------------------------------------------------------------------ */

const VISUAL = {
  pode: {
    icone: "certo",
    fundo: "bg-white text-stone-900",
    selo: "rounded-full bg-emerald-800 text-white",
    botao: "bg-stone-900 text-white",
    outro: "border-2 border-stone-900 text-stone-900",
  },
  nao: {
    icone: "errado",
    fundo: "bg-red-950 text-white",
    selo: "rounded-2xl bg-white text-red-950",
    botao: "bg-white text-stone-900",
    outro: "border-2 border-white text-white",
  },
  espere: {
    icone: "espera",
    fundo: "bg-amber-300 text-stone-900",
    selo: "rotate-45 rounded-2xl bg-stone-900 text-amber-300",
    botao: "bg-stone-900 text-white",
    outro: "border-2 border-stone-900 text-stone-900",
  },
};

function TelaCheia({ tipo, titulo, motivo, detalhe, nota, ocupado, acoes }) {
  const visual = VISUAL[tipo];
  const caixa = useRef(null);
  // Um toque duplo no botão anterior não pode fechar o resultado sem ninguém ler.
  const [liberado, setLiberado] = useState(false);

  useEffect(() => {
    caixa.current?.focus();
    vibrar(tipo === "pode" ? 200 : [120, 80, 120, 80, 120]);
    const antes = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const relogio = setTimeout(() => setLiberado(true), 700);
    return () => {
      clearTimeout(relogio);
      document.body.style.overflow = antes;
    };
  }, [tipo]);

  return createPortal(
    <div
      ref={caixa}
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="carta-resultado-titulo"
      aria-describedby="carta-resultado-motivo"
      tabIndex={-1}
      style={{ zIndex: 9999 }}
      className={`fixed inset-0 overflow-y-auto focus:outline-none ${visual.fundo}`}
    >
      <div className="mx-auto flex min-h-full max-w-md flex-col px-5 py-6">
        <div className="flex flex-1 flex-col items-center justify-center text-center">
          <div className={`flex h-32 w-32 items-center justify-center ${visual.selo}`}>
            <Icone
              nome={visual.icone}
              className={`h-24 w-24 ${tipo === "espere" ? "-rotate-45" : ""}`}
            />
          </div>
          <h2
            id="carta-resultado-titulo"
            className="mt-8 font-black uppercase leading-none tracking-tight"
            style={{ fontSize: "clamp(2.75rem, 15.5vw, 4.5rem)" }}
          >
            {titulo}
          </h2>
          <p id="carta-resultado-motivo" className="mt-5 text-2xl font-bold leading-snug">
            {motivo}
          </p>
          {detalhe && <p className="mt-3 text-lg leading-snug">{detalhe}</p>}
          {nota && (
            <p className="mt-4 flex items-center gap-2 text-base">
              <Icone nome={nota.icone} className="h-4 w-4 shrink-0" />
              {nota.texto}
            </p>
          )}
        </div>
        <div className="mt-8 space-y-3">
          {acoes.map((acao, indice) => (
            <button
              key={acao.texto}
              type="button"
              disabled={!liberado || ocupado}
              onClick={acao.fazer}
              className={`min-h-[60px] w-full rounded-xl px-4 py-3 text-xl font-bold focus:outline-none focus-visible:ring-4 focus-visible:ring-sky-500 ${
                indice === 0 ? visual.botao : visual.outro
              }`}
            >
              {ocupado && indice === 0 ? "Consultando..." : acao.texto}
            </button>
          ))}
        </div>
      </div>
    </div>,
    document.body
  );
}

/* ------------------------------------------------------------------ */
/* Campos com máscara (mantêm o cursor ao corrigir no meio)            */
/* ------------------------------------------------------------------ */

// Devolve a função que anota, no onChange, quantos dígitos há antes do cursor.
function useCursorDaMascara(campo) {
  const cursor = useRef(null);

  useLayoutEffect(() => {
    if (cursor.current === null || !campo.current) return;
    const texto = campo.current.value;
    let posicao = 0;
    let vistos = 0;
    while (posicao < texto.length && vistos < cursor.current) {
      if (/\d/.test(texto[posicao])) vistos += 1;
      posicao += 1;
    }
    campo.current.setSelectionRange(posicao, posicao);
    cursor.current = null;
  });

  return ({ value, selectionStart }) => {
    cursor.current = soDigitos(value.slice(0, selectionStart ?? value.length)).length;
  };
}

function CampoCpf({ valor, onMudar, desativado, invalido }) {
  const campo = useRef(null);
  const anotarCursor = useCursorDaMascara(campo);

  useEffect(() => {
    campo.current?.focus();
  }, []);

  return (
    <input
      ref={campo}
      id="carta-cpf"
      type="text"
      inputMode="numeric"
      autoComplete="off"
      enterKeyHint="done"
      placeholder="000.000.000-00"
      value={formatarCpf(valor)}
      disabled={desativado}
      aria-invalid={invalido}
      aria-describedby="carta-cpf-ajuda"
      onChange={(evento) => {
        anotarCursor(evento.target);
        onMudar(soDigitos(evento.target.value).slice(0, 11));
      }}
      className={`${CAMPO} text-center text-3xl font-bold tabular-nums`}
    />
  );
}

// Nome e aceite só aparecem depois que o telefone começa a ser digitado:
// quem não vai dar o número segue direto para o botão de registrar.
function CamposContato({ contato, onMudar, erro, desativado }) {
  const campo = useRef(null);
  const anotarCursor = useCursorDaMascara(campo);

  // Telefone recusado: volta para o campo assim que ele for liberado.
  useEffect(() => {
    if (erro && !desativado) campo.current?.focus();
  }, [erro, desativado]);

  return (
    <div className="space-y-3">
      <div>
        <label htmlFor="carta-telefone" className={ROTULO}>
          WhatsApp do cliente (opcional)
        </label>
        <input
          ref={campo}
          id="carta-telefone"
          type="text"
          inputMode="tel"
          autoComplete="off"
          enterKeyHint="done"
          placeholder="(16) 99999-9999"
          value={contato.telefone}
          disabled={desativado}
          aria-invalid={Boolean(erro)}
          onChange={(evento) => {
            anotarCursor(evento.target);
            const telefone = formatarTelefone(evento.target.value);
            onMudar(telefone ? { ...contato, telefone } : CONTATO_VAZIO);
          }}
          className={`${CAMPO} text-xl font-bold tabular-nums`}
        />
      </div>
      <Aviso>{erro && `${erro}. Se preferir, apague o número e siga sem ele.`}</Aviso>
      {contato.telefone && (
        <>
          <label className="flex min-h-[56px] items-center gap-3 rounded-xl border-2 border-stone-900 bg-white p-3 text-base font-bold leading-snug">
            <input
              id="carta-aceita-contato"
              type="checkbox"
              checked={contato.aceita}
              disabled={desativado}
              onChange={(evento) => onMudar({ ...contato, aceita: evento.target.checked })}
              className="h-7 w-7 shrink-0"
            />
            O cliente aceita receber promoções do EMAÚS no WhatsApp
          </label>
          {!contato.aceita && (
            <p role="status" className="flex items-start gap-2 text-base font-semibold text-stone-800">
              <Icone nome="espera" className="mt-0.5 h-5 w-5 shrink-0" />
              Sem marcar a caixa, o número não será guardado. O drink sai do mesmo jeito.
            </p>
          )}
          <div>
            <label htmlFor="carta-nome" className={ROTULO}>
              Nome do cliente (opcional)
            </label>
            <input
              id="carta-nome"
              type="text"
              autoComplete="off"
              maxLength={60}
              value={contato.nome}
              disabled={desativado}
              onChange={(evento) => onMudar({ ...contato, nome: evento.target.value })}
              className={`${CAMPO} text-lg`}
            />
          </div>
        </>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Atendimento: ler carta -> CPF -> resultado                          */
/* ------------------------------------------------------------------ */

const FALHA_CAMERA = {
  negada:
    "A câmera está bloqueada neste celular. Digite o código da carta abaixo ou libere a câmera nas permissões do navegador.",
  indisponivel: "Não consegui abrir a câmera. Digite o código impresso na carta.",
  caiu: "A câmera parou. Ligue de novo ou digite o código impresso na carta.",
};

function lerCodigoDaRota() {
  if (typeof window === "undefined") return "";
  return new URLSearchParams(window.location.search).get("codigo") || "";
}

function Atendimento({ api, onEtapa, onRegistrou }) {
  const [codigoDaRota] = useState(lerCodigoDaRota);
  const [etapa, setEtapa] = useState("ler"); // ler | cpf
  const [texto, setTexto] = useState(() => {
    const codigo = extrairCodigo(codigoDaRota);
    return codigo ? formatarCodigo(codigo) : codigoDaRota;
  });
  const [cameraLigada, setCameraLigada] = useState(false);
  const [aviso, setAviso] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [carta, setCarta] = useState(null); // {codigo, numero}
  const [cpf, setCpf] = useState("");
  const [drink, setDrink] = useState("");
  const [erroCpf, setErroCpf] = useState("");
  const [contato, setContato] = useState(CONTATO_VAZIO);
  const [erroTelefone, setErroTelefone] = useState("");
  const [resultado, setResultado] = useState(null);

  const trava = useRef(false);
  const vez = useRef(0); // descarta respostas de uma tela que já saiu
  const retomarCamera = useRef(false);
  const campoCodigo = useRef(null);
  const ultimaRegistrada = useRef(null);
  // Envios sem resposta: codigo -> CPFs mascarados tentados. Só em memória.
  const pendentes = useRef({});

  useEffect(() => {
    onEtapa(etapa);
  }, [etapa, onEtapa]);

  useEffect(
    () => () => {
      vez.current += 1;
      trava.current = false;
    },
    []
  );

  const mostrarNao = useCallback((motivo, detalhe, extra) => {
    setResultado({ tipo: "nao", titulo: "Não entregar", motivo, detalhe, ...extra });
  }, []);

  const mostrarPode = useCallback(
    (codigo, numero, detalhe, nota) => {
      delete pendentes.current[codigo];
      ultimaRegistrada.current = codigo;
      setCpf("");
      setDrink("");
      setContato(CONTATO_VAZIO);
      setResultado({
        tipo: "pode",
        titulo: "Pode entregar",
        motivo: `1 drink da carta ${tresCasas(numero)}`,
        detalhe,
        nota,
      });
      onRegistrou();
    },
    [onRegistrou]
  );

  const mostrarEspere = useCallback((codigo, detalhe) => {
    setResultado({
      tipo: "espere",
      titulo: "Espere",
      motivo: "A conexão falhou. Não sabemos se o registro foi gravado.",
      detalhe: detalhe || "Consulte a carta de novo antes de entregar o drink.",
      codigo,
    });
  }, []);

  // A carta aparece usada, mas um envio nosso ficou sem resposta: confere no
  // resumo se o registro é deste atendimento (mesma carta e mesmo CPF).
  const conferirPendente = useCallback(
    async (codigo, numero) => {
      const { data } = await api.get("/cartas/resumo", { timeout: ESPERA_MS });
      if (!Array.isArray(data?.ultimos)) throw new Error("resposta inesperada");
      return data.ultimos.find(
        (item) =>
          Number(item.numero) === Number(numero) &&
          pendentes.current[codigo]?.includes(item.cpf_mascarado)
      );
    },
    [api]
  );

  const resolverUsada = useCallback(
    async (codigo, numero, minhaVez, motivoPadrao, extra) => {
      if (pendentes.current[codigo]) {
        let registro;
        try {
          registro = await conferirPendente(codigo, numero);
        } catch {
          if (minhaVez === vez.current) {
            mostrarEspere(codigo, "Ainda não consegui conferir. Tente consultar de novo.");
          }
          return;
        }
        if (minhaVez !== vez.current) return;
        if (registro) {
          mostrarPode(
            codigo,
            numero,
            `O registro tinha sido gravado${
              registro.em ? ` em ${formatarQuando(registro.em)}` : ""
            }. CPF ${registro.cpf_mascarado}`
          );
          return;
        }
        delete pendentes.current[codigo];
      }
      mostrarNao(motivoPadrao, `Carta ${tresCasas(numero)}`, extra);
    },
    [conferirPendente, mostrarEspere, mostrarNao, mostrarPode]
  );

  const consultar = useCallback(
    async (codigo) => {
      if (trava.current) return;
      trava.current = true;
      const minhaVez = vez.current;
      setCameraLigada(false);
      setOcupado(true);
      setAviso("");
      try {
        const { data } = await api.get(`/public/cartas/${codigo}`, { timeout: ESPERA_MS });
        if (minhaVez !== vez.current) return;
        const numero = data?.numero;
        const nome = `Carta ${tresCasas(numero)}`;
        const inicio = diaMes(data?.inicio) || "25/12";
        const fim = diaMes(data?.fim) || "15/01";
        setTexto(formatarCodigo(codigo));
        if (data?.status === "valida") {
          setCarta({ codigo, numero });
          setErroCpf(
            pendentes.current[codigo]
              ? "O envio anterior não foi gravado. Confira o CPF e confirme de novo."
              : ""
          );
          setResultado(null);
          setEtapa("cpf");
        } else if (data?.status === "usada") {
          await resolverUsada(codigo, numero, minhaVez, "Esta carta já foi usada");
        } else if (data?.status === "anulada") {
          mostrarNao("Esta carta foi anulada", `${nome}. Em caso de dúvida, chame o gerente.`);
        } else if (data?.status === "aguardando") {
          mostrarNao(
            `A retirada só começa em ${inicio}`,
            `${nome} está certa. Peça para o cliente guardar e voltar de ${inicio} a ${fim}.`
          );
        } else if (data?.status === "encerrada") {
          mostrarNao(`O prazo terminou em ${fim}`, nome);
        } else {
          throw new Error("resposta inesperada");
        }
      } catch (erro) {
        if (minhaVez !== vez.current) return;
        const falha = lerErro(erro);
        if (falha.codigo === "CARTA_NAO_EXISTE") {
          mostrarNao(
            "Esta carta não existe",
            `Código ${formatarCodigo(codigo)}. Confira se digitou igual ao impresso.`,
            { corrigirCodigo: true }
          );
        } else if (pendentes.current[codigo]) {
          mostrarEspere(codigo, "Ainda sem resposta do sistema. Tente consultar de novo.");
        } else {
          setTexto(formatarCodigo(codigo));
          setAviso("Não consegui consultar a carta. Veja a internet e toque em Consultar de novo.");
        }
      } finally {
        if (minhaVez === vez.current) {
          trava.current = false;
          setOcupado(false);
        }
      }
    },
    [api, mostrarEspere, mostrarNao, resolverUsada]
  );

  // /cartas?codigo=... : preenche e já consulta. Tira o código do endereço para
  // que recarregar a página depois não reabra a carta anterior.
  useEffect(() => {
    if (!codigoDaRota) return;
    const endereco = new URL(window.location.href);
    if (endereco.searchParams.has("codigo")) {
      endereco.searchParams.delete("codigo");
      window.history.replaceState(window.history.state, "", endereco);
    }
    const codigo = extrairCodigo(codigoDaRota);
    if (codigo) consultar(codigo);
    else setAviso("O código do endereço está incompleto. Confira com o impresso na carta.");
  }, [codigoDaRota, consultar]);

  // Se a câmera já foi autorizada antes, abre direto: um toque a menos.
  useEffect(() => {
    if (codigoDaRota) return undefined;
    let vivo = true;
    navigator.permissions
      ?.query({ name: "camera" })
      .then((permissao) => vivo && permissao.state === "granted" && setCameraLigada(true))
      .catch(() => {});
    return () => {
      vivo = false;
    };
  }, [codigoDaRota]);

  // Celular bloqueado ou outra aba: desliga a câmera e religa na volta.
  useEffect(() => {
    const aoTrocar = () => {
      if (document.hidden) {
        setCameraLigada((ligada) => {
          retomarCamera.current = ligada;
          return false;
        });
      } else if (retomarCamera.current) {
        retomarCamera.current = false;
        setCameraLigada(true);
      }
    };
    document.addEventListener("visibilitychange", aoTrocar);
    return () => document.removeEventListener("visibilitychange", aoTrocar);
  }, []);

  const aoLerQr = (lido) => {
    const codigo = extrairCodigo(lido);
    if (!codigo) {
      setAviso("Este QR não é de uma carta do EMAÚS.");
      return false;
    }
    if (codigo === ultimaRegistrada.current) {
      setAviso("Esta é a carta que você acabou de registrar. Mostre a próxima.");
      return false;
    }
    vibrar(60);
    consultar(codigo);
    return true;
  };

  const aoFalharCamera = (tipo) => {
    setCameraLigada(false);
    setAviso(FALHA_CAMERA[tipo]);
    campoCodigo.current?.focus();
  };

  const aoDigitarCodigo = (valor) => {
    setAviso("");
    const codigo = extrairCodigo(valor);
    if (codigo) setTexto(formatarCodigo(codigo));
    else if (/[/:?=]/.test(valor)) setTexto(valor);
    else setTexto(formatarCodigo(normalizarCodigo(valor).slice(0, 12)));
  };

  const enviarCodigo = (evento) => {
    evento.preventDefault();
    const codigo = extrairCodigo(texto);
    if (codigo) {
      document.activeElement?.blur?.();
      consultar(codigo);
      return;
    }
    const digitado = normalizarCodigo(texto);
    if (/[/:?=]/.test(texto)) setAviso("Este endereço não é de uma carta do EMAÚS.");
    else if (digitado.includes("U"))
      setAviso("Os códigos não têm a letra U. Veja se na carta é um V.");
    else setAviso(`O código tem 12 letras e números. Você digitou ${digitado.length}.`);
  };

  const resgatar = async (evento) => {
    evento.preventDefault();
    if (trava.current) return;
    if (!cpfValido(cpf)) {
      setErroCpf(
        cpf.length < 11
          ? "Faltam números no CPF."
          : "Este CPF não existe. Confira os números com o cliente."
      );
      return;
    }
    const problema = contatoInvalido(contato);
    setErroTelefone(problema);
    if (problema) return;
    trava.current = true;
    const minhaVez = vez.current;
    const { codigo, numero } = carta;
    const mascarado = mascararCpf(cpf);
    setOcupado(true);
    setErroCpf("");
    document.activeElement?.blur?.();
    try {
      const corpo = { codigo, cpf, ...corpoContato(contato) };
      if (drink.trim()) corpo.drink = drink.trim();
      const { data } = await api.post("/cartas/resgatar", corpo, { timeout: ESPERA_MS });
      if (minhaVez !== vez.current) return;
      if (data?.ok !== true) throw new Error("resposta inesperada");
      mostrarPode(
        codigo,
        data.numero ?? numero,
        `CPF ${data.cpf_mascarado || mascarado} registrado`,
        notaContato(contato, data)
      );
    } catch (erro) {
      if (minhaVez !== vez.current) return;
      const falha = lerErro(erro);
      const nome = `Carta ${tresCasas(numero)}`;
      if (falha.incerto) {
        pendentes.current[codigo] = [...(pendentes.current[codigo] || []), mascarado];
        mostrarEspere(codigo);
      } else if (falha.codigo === "CPF_INVALIDO") {
        setErroCpf(falha.mensagem || "CPF inválido. Confira os números com o cliente.");
      } else if (falha.codigo === "TELEFONE_INVALIDO") {
        setErroTelefone(MSG_INVALIDO);
      } else if (falha.codigo === "CARTA_USADA") {
        await resolverUsada(codigo, numero, minhaVez, "Esta carta já foi usada");
      } else if (falha.codigo === "CPF_JA_USOU") {
        await resolverUsada(codigo, numero, minhaVez, "Este CPF já pegou o drink", {
          detalhe: `É 1 drink da carta por CPF. A ${nome.toLowerCase()} não foi gasta.`,
          corrigirCpf: true,
        });
      } else if (falha.codigo === "CARTA_ANULADA") {
        mostrarNao("Esta carta foi anulada", `${nome}. Em caso de dúvida, chame o gerente.`);
      } else if (falha.codigo === "CARTA_NAO_EXISTE") {
        mostrarNao("Esta carta não existe", nome);
      } else if (falha.codigo === "FORA_DO_PERIODO") {
        mostrarNao(falha.mensagem || "Fora do prazo de retirada", nome);
      } else if (falha.status === 401) {
        mostrarNao("Seu acesso expirou", "Nada foi registrado. Entre de novo no sistema e repita.");
      } else if (falha.status === 403) {
        mostrarNao("Seu perfil não pode registrar", "Nada foi registrado. Chame o gerente.");
      } else {
        mostrarNao(falha.mensagem || "O sistema recusou o registro", `${nome}. Chame o gerente.`);
      }
    } finally {
      if (minhaVez === vez.current) {
        trava.current = false;
        setOcupado(false);
      }
    }
  };

  const recomecar = (ligarCamera) => {
    setResultado(null);
    setCarta(null);
    setCpf("");
    setDrink("");
    setContato(CONTATO_VAZIO);
    setErroCpf("");
    setErroTelefone("");
    setTexto("");
    setAviso("");
    setEtapa("ler");
    setCameraLigada(ligarCamera);
  };

  const proxima = async () => {
    recomecar(false);
    try {
      const permissao = await navigator.permissions.query({ name: "camera" });
      if (permissao.state === "granted") setCameraLigada(true);
    } catch {
      /* navegador sem consulta de permissão: fica o botão da câmera */
    }
  };

  let acoes = [];
  if (resultado?.tipo === "espere") {
    acoes = [
      { texto: "Consultar a carta de novo", fazer: () => consultar(resultado.codigo) },
      { texto: "Sair sem entregar", fazer: () => recomecar(false) },
    ];
  } else if (resultado) {
    acoes = [{ texto: "Próxima carta", fazer: proxima }];
    if (resultado.corrigirCpf) {
      acoes.push({
        texto: "Digitei o CPF errado",
        fazer: () => {
          setResultado(null);
          setErroCpf("");
        },
      });
    }
    if (resultado.corrigirCodigo) {
      acoes.push({
        texto: "Corrigir o código",
        fazer: () => {
          setResultado(null);
          setTimeout(() => campoCodigo.current?.focus(), 0);
        },
      });
    }
  }

  return (
    <>
      {etapa === "ler" ? (
        <div className="space-y-5">
          {cameraLigada ? (
            <>
              <Camera onTexto={aoLerQr} onFalha={aoFalharCamera} />
              <button type="button" className={BOTAO_CLARO} onClick={() => setCameraLigada(false)}>
                Desligar câmera
              </button>
            </>
          ) : (
            <button
              type="button"
              disabled={ocupado}
              onClick={() => {
                setAviso("");
                setCameraLigada(true);
              }}
              style={{ minHeight: 160 }}
              className={`${BOTAO_ESCURO} flex-col`}
            >
              <Icone nome="camera" className="h-16 w-16" />
              {ocupado ? "Consultando a carta..." : "Ler QR da carta"}
            </button>
          )}
          <Aviso>{aviso}</Aviso>
          <form onSubmit={enviarCodigo} className="space-y-3">
            <div>
              <label htmlFor="carta-codigo" className={ROTULO}>
                Ou digite o código da carta
              </label>
              <input
                ref={campoCodigo}
                id="carta-codigo"
                type="text"
                value={texto}
                onChange={(evento) => aoDigitarCodigo(evento.target.value)}
                placeholder="XXXX-XXXX-XXXX"
                autoComplete="off"
                autoCorrect="off"
                autoCapitalize="characters"
                spellCheck={false}
                enterKeyHint="search"
                disabled={ocupado}
                className={`${CAMPO} text-center font-mono text-2xl font-bold`}
              />
            </div>
            <button type="submit" disabled={ocupado || !texto} className={BOTAO_CLARO}>
              {ocupado ? "Consultando..." : "Consultar carta"}
            </button>
          </form>
        </div>
      ) : (
        <form onSubmit={resgatar} className="space-y-5" noValidate>
          <div className="flex items-center gap-4 rounded-2xl border-2 border-stone-900 bg-white p-4">
            <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-emerald-800 text-white">
              <Icone nome="certo" className="h-9 w-9" />
            </span>
            <div>
              <p className="text-2xl font-black leading-tight text-stone-900">
                Carta {tresCasas(carta?.numero)} válida
              </p>
              <p className="text-base font-semibold text-stone-700">
                Falta o CPF. Ainda não entregue o drink.
              </p>
            </div>
          </div>
          <div>
            <label htmlFor="carta-cpf" className={ROTULO}>
              CPF do cliente
            </label>
            <CampoCpf
              valor={cpf}
              desativado={ocupado}
              invalido={Boolean(erroCpf)}
              onMudar={(digitos) => {
                setCpf(digitos);
                setErroCpf(
                  digitos.length === 11 && !cpfValido(digitos)
                    ? "Este CPF não existe. Confira os números com o cliente."
                    : ""
                );
              }}
            />
            <p id="carta-cpf-ajuda" className="mt-1 text-base text-stone-700">
              Vale 1 drink da carta por CPF. O drink do post é à parte.
            </p>
          </div>
          <Aviso>{erroCpf}</Aviso>
          <CamposContato
            contato={contato}
            erro={erroTelefone}
            desativado={ocupado}
            onMudar={(novo) => {
              setContato(novo);
              setErroTelefone("");
            }}
          />
          <button type="submit" disabled={ocupado || !cpfValido(cpf)} className={BOTAO_ESCURO}>
            {ocupado ? "Registrando, aguarde..." : "Registrar drink"}
          </button>
          <div>
            <label htmlFor="carta-drink" className={ROTULO}>
              Qual drink? (opcional)
            </label>
            <input
              id="carta-drink"
              type="text"
              value={drink}
              maxLength={60}
              autoComplete="off"
              disabled={ocupado}
              onChange={(evento) => setDrink(evento.target.value)}
              className={`${CAMPO} text-lg`}
            />
          </div>
          <button
            type="button"
            disabled={ocupado}
            onClick={() => recomecar(false)}
            className={BOTAO_CLARO}
          >
            Cancelar e ler outra
          </button>
        </form>
      )}
      {resultado && (
        <TelaCheia
          key={`${resultado.tipo}-${resultado.motivo}`}
          tipo={resultado.tipo}
          titulo={resultado.titulo}
          motivo={resultado.motivo}
          detalhe={resultado.detalhe}
          nota={resultado.nota}
          ocupado={ocupado}
          acoes={acoes}
        />
      )}
    </>
  );
}

/* ------------------------------------------------------------------ */
/* Resumo                                                              */
/* ------------------------------------------------------------------ */

function Resumo({ resumo, erro, carregando, onAtualizar }) {
  const numeros = resumo
    ? [
        ["Disponíveis", resumo.disponiveis],
        ["Anuladas", resumo.anuladas],
        ["Total", resumo.total],
      ]
    : [];
  return (
    <div className="space-y-5">
      <Aviso>{erro}</Aviso>
      {resumo && (
        <>
          <section className="rounded-2xl border-2 border-stone-900 bg-white p-5">
            <p className="text-base font-bold text-stone-700">Drinks entregues</p>
            <p className="text-6xl font-black tabular-nums text-stone-900">{resumo.usadas}</p>
            <dl className="mt-4 grid grid-cols-3 gap-2 border-t border-stone-300 pt-4">
              {numeros.map(([nome, valor]) => (
                <div key={nome}>
                  <dt className="text-sm font-semibold text-stone-700">{nome}</dt>
                  <dd className="text-2xl font-bold tabular-nums text-stone-900">{valor}</dd>
                </div>
              ))}
            </dl>
            {resumo.bonus && (
              <p className="mt-4 border-t border-stone-300 pt-4 text-base font-semibold text-stone-900">
                Drinks do post entregues: {resumo.bonus.entregues}
              </p>
            )}
            {typeof resumo.contatos === "number" && (
              <p className="mt-4 border-t border-stone-300 pt-4 text-base font-semibold text-stone-900">
                Contatos de WhatsApp salvos: {resumo.contatos}
              </p>
            )}
          </section>
          <section>
            <h2 className="mb-2 text-xl font-bold text-stone-900">Últimos resgates</h2>
            {resumo.ultimos.length === 0 ? (
              <p className="text-base text-stone-700">Nenhum drink registrado ainda.</p>
            ) : (
              <ul className="divide-y divide-stone-300 rounded-2xl border border-stone-400 bg-white">
                {resumo.ultimos.map((item) => (
                  <li key={`${item.numero}-${item.em}`} className="flex gap-4 p-4">
                    <span className="text-2xl font-black tabular-nums text-stone-900">
                      {tresCasas(item.numero)}
                    </span>
                    <span className="min-w-0 flex-1 text-base text-stone-800">
                      <span className="block font-semibold tabular-nums">{item.cpf_mascarado}</span>
                      <span className="block break-words">
                        {[item.drink, item.por_nome && `por ${item.por_nome}`]
                          .filter(Boolean)
                          .join(", ")}
                      </span>
                      <span className="block text-sm text-stone-600">
                        {formatarQuando(item.em)}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
      <button type="button" disabled={carregando} onClick={onAtualizar} className={BOTAO_CLARO}>
        {carregando ? "Atualizando..." : "Atualizar"}
      </button>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Gerente: estornar, anular e reativar faixa                          */
/* ------------------------------------------------------------------ */

function CampoNumero({ id, rotulo, valor, onMudar, desativado }) {
  return (
    <div className="flex-1">
      <label htmlFor={id} className={ROTULO}>
        {rotulo}
      </label>
      <input
        id={id}
        type="text"
        inputMode="numeric"
        autoComplete="off"
        value={valor}
        disabled={desativado}
        onChange={(evento) => onMudar(soDigitos(evento.target.value).slice(0, 4))}
        className={`${CAMPO} text-2xl font-bold tabular-nums`}
      />
    </div>
  );
}

function CampoMotivo({ id, valor, onMudar, desativado }) {
  return (
    <div>
      <label htmlFor={id} className={ROTULO}>
        Motivo
      </label>
      <input
        id={id}
        type="text"
        autoComplete="off"
        maxLength={200}
        value={valor}
        disabled={desativado}
        onChange={(evento) => onMudar(evento.target.value)}
        className={`${CAMPO} text-lg`}
      />
    </div>
  );
}

// Formulário em dois passos: preencher -> conferir na própria tela -> enviar.
function AcaoGerente({ titulo, explicacao, botao, campos, limpar, preparar, enviar, onFeito }) {
  const [pedido, setPedido] = useState(null);
  const [aviso, setAviso] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const trava = useRef(false);
  const vivo = useRef(true);
  const confirmacao = useRef(null);

  useEffect(() => {
    vivo.current = true;
    return () => {
      vivo.current = false;
    };
  }, []);

  useEffect(() => {
    if (!pedido) return;
    confirmacao.current?.focus();
    confirmacao.current?.scrollIntoView({ block: "center" });
  }, [pedido]);

  const conferir = (evento) => {
    evento.preventDefault();
    const resposta = preparar();
    if (resposta.erro) {
      setAviso({ tipo: "errado", texto: resposta.erro });
      return;
    }
    setAviso(null);
    setPedido(resposta);
  };

  const confirmar = async () => {
    if (trava.current) return;
    trava.current = true;
    setOcupado(true);
    try {
      const texto = await enviar(pedido.dados);
      if (!vivo.current) return;
      setAviso({ tipo: "certo", texto });
      limpar();
    } catch (erro) {
      if (!vivo.current) return;
      const falha = lerErro(erro);
      let texto = falha.mensagem || "O sistema recusou. Nada foi mudado.";
      if (falha.incerto) {
        texto = "A conexão falhou e não sabemos se foi gravado. Veja o Resumo antes de repetir.";
      } else if (falha.status === 401) texto = "Seu acesso expirou. Entre de novo no sistema.";
      setAviso({ tipo: "errado", texto });
    } finally {
      trava.current = false;
      if (vivo.current) {
        setOcupado(false);
        setPedido(null);
        onFeito();
      }
    }
  };

  return (
    <section className="space-y-4 rounded-2xl border border-stone-400 bg-white p-4">
      <div>
        <h2 className="text-xl font-bold text-stone-900">{titulo}</h2>
        <p className="mt-1 text-base text-stone-700">{explicacao}</p>
      </div>
      {pedido ? (
        <div
          ref={confirmacao}
          tabIndex={-1}
          role="group"
          aria-label="Confirmação"
          className="space-y-3 rounded-xl border-4 border-stone-900 bg-amber-100 p-4 focus:outline-none"
        >
          <p className="text-xl font-black text-stone-900">{pedido.pergunta}</p>
          <p className="text-base text-stone-900">{pedido.efeito}</p>
          <p className="break-words text-base text-stone-900">Motivo: {pedido.dados.motivo}</p>
          <button type="button" disabled={ocupado} onClick={() => setPedido(null)} className={BOTAO_CLARO}>
            Voltar
          </button>
          <button type="button" disabled={ocupado} onClick={confirmar} className={BOTAO_ESCURO}>
            {ocupado ? "Enviando..." : pedido.confirmar}
          </button>
        </div>
      ) : (
        <form onSubmit={conferir} className="space-y-4" noValidate>
          {campos}
          <button type="submit" className={BOTAO_CLARO}>
            {botao}
          </button>
        </form>
      )}
      <Aviso tipo={aviso?.tipo}>{aviso?.texto}</Aviso>
    </section>
  );
}

// Anular e reativar são a mesma ação sobre uma faixa, com textos e rota diferentes.
const FAIXA = {
  anular: {
    rota: "/cartas/anular",
    retorno: "anuladas",
    titulo: "Anular cartas",
    explicacao: "Use para cartas perdidas, rasgadas ou que sobraram. As já usadas não mudam.",
    verbo: "anular",
    efeito: "Quem estiver com elas não vai conseguir o drink. Se errar, use Reativar cartas.",
    feito: ["1 carta anulada.", "cartas anuladas."],
    fora: "já usada ou já anulada",
  },
  reativar: {
    rota: "/cartas/reativar",
    retorno: "reativadas",
    titulo: "Reativar cartas",
    explicacao: "Use para desfazer uma anulação feita por engano.",
    verbo: "reativar",
    efeito: "As cartas anuladas dessa faixa voltam a valer um drink.",
    feito: ["1 carta reativada.", "cartas reativadas."],
    fora: "não estava anulada",
  },
};

function FaixaCartas({ api, tipo, total, onFeito }) {
  const t = FAIXA[tipo];
  const [de, setDe] = useState("");
  const [ate, setAte] = useState("");
  const [motivo, setMotivo] = useState("");
  const verbo = t.verbo[0].toUpperCase() + t.verbo.slice(1);

  return (
    <AcaoGerente
      titulo={t.titulo}
      explicacao={t.explicacao}
      botao={`Conferir antes de ${t.verbo}`}
      onFeito={onFeito}
      limpar={() => {
        setDe("");
        setAte("");
        setMotivo("");
      }}
      preparar={() => {
        const inicio = Number(de);
        const fim = ate === "" ? inicio : Number(ate);
        if (!(inicio >= 1 && inicio <= total && fim >= 1 && fim <= total))
          return { erro: `Digite números de 1 a ${total}.` };
        if (fim < inicio) return { erro: "O segundo número não pode ser menor que o primeiro." };
        if (motivo.trim().length < 3) return { erro: "Escreva o motivo." };
        const quantas = fim - inicio + 1;
        return {
          dados: { de: inicio, ate: fim, motivo: motivo.trim() },
          pergunta:
            quantas === 1
              ? `${verbo} a carta ${tresCasas(inicio)}?`
              : `${verbo} ${quantas} cartas, da ${tresCasas(inicio)} até a ${tresCasas(fim)}?`,
          efeito: t.efeito,
          confirmar: `Sim, ${t.verbo} ${quantas === 1 ? "a carta" : `${quantas} cartas`}`,
        };
      }}
      enviar={async (dados) => {
        const { data } = await api.post(t.rota, dados, { timeout: ESPERA_MS });
        const n = data?.[t.retorno];
        if (typeof n !== "number") throw new Error("resposta inesperada");
        const feitas = n === 1 ? t.feito[0] : `${n} ${t.feito[1]}`;
        const fora = dados.ate - dados.de + 1 - n;
        return fora > 0 ? `${feitas} Sem mudança: ${fora} (${t.fora}).` : feitas;
      }}
      campos={
        <>
          <div className="flex gap-3">
            <CampoNumero id={`${tipo}-de`} rotulo="Da carta" valor={de} onMudar={setDe} />
            <CampoNumero id={`${tipo}-ate`} rotulo="Até a carta" valor={ate} onMudar={setAte} />
          </div>
          <CampoMotivo id={`${tipo}-motivo`} valor={motivo} onMudar={setMotivo} />
        </>
      }
    />
  );
}

function Gerente({ api, resumo, onFeito }) {
  const total = resumo?.total || TOTAL_PADRAO;
  const [numero, setNumero] = useState("");
  const [motivoEstorno, setMotivoEstorno] = useState("");
  const numeroValido = (n) => n >= 1 && n <= total;

  return (
    <div className="space-y-6">
      <AcaoGerente
        titulo="Desfazer um resgate"
        explicacao="Use quando o drink foi registrado e não foi entregue."
        botao="Conferir antes de desfazer"
        onFeito={onFeito}
        limpar={() => {
          setNumero("");
          setMotivoEstorno("");
        }}
        preparar={() => {
          const n = Number(numero);
          if (!numeroValido(n)) return { erro: `Digite o número da carta, de 1 a ${total}.` };
          if (motivoEstorno.trim().length < 3) return { erro: "Escreva o motivo." };
          const registro = resumo?.ultimos.find((item) => Number(item.numero) === n);
          return {
            dados: { numero: n, motivo: motivoEstorno.trim() },
            pergunta: `Desfazer o resgate da carta ${tresCasas(n)}?`,
            efeito: `${
              registro
                ? `Registro de ${formatarQuando(registro.em)}, CPF ${registro.cpf_mascarado}. `
                : ""
            }A carta e o CPF voltam a valer um drink.`,
            confirmar: "Sim, desfazer resgate",
          };
        }}
        enviar={async (dados) => {
          const { data } = await api.post("/cartas/estornar", dados, { timeout: ESPERA_MS });
          if (data?.ok !== true) throw new Error("resposta inesperada");
          return `Resgate da carta ${tresCasas(dados.numero)} desfeito.`;
        }}
        campos={
          <>
            <CampoNumero id="estorno-numero" rotulo="Número da carta" valor={numero} onMudar={setNumero} />
            <CampoMotivo id="estorno-motivo" valor={motivoEstorno} onMudar={setMotivoEstorno} />
          </>
        }
      />
      <FaixaCartas api={api} tipo="anular" total={total} onFeito={onFeito} />
      <FaixaCartas api={api} tipo="reativar" total={total} onFeito={onFeito} />
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Bônus: postou foto na loja, com a localização e marcando = 1 drink  */
/* ------------------------------------------------------------------ */

function Bonus({ api, gerente, onFeito }) {
  const [cpf, setCpf] = useState("");
  const [viu, setViu] = useState(false);
  const [erroCpf, setErroCpf] = useState("");
  const [contato, setContato] = useState(CONTATO_VAZIO);
  const [erroTelefone, setErroTelefone] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [resultado, setResultado] = useState(null);
  const [cpfEstorno, setCpfEstorno] = useState("");
  const [motivo, setMotivo] = useState("");
  const trava = useRef(false);
  const semResposta = useRef(new Set()); // registros sem resposta; só em memória

  const limpar = () => {
    setCpf("");
    setViu(false);
    setContato(CONTATO_VAZIO);
    setErroCpf("");
    setErroTelefone("");
    setResultado(null);
  };

  const enviar = async (evento) => {
    evento?.preventDefault();
    if (trava.current || !viu || !cpfValido(cpf)) return;
    const problema = contatoInvalido(contato);
    setErroTelefone(problema);
    if (problema) return;
    trava.current = true;
    setOcupado(true);
    setErroCpf("");
    document.activeElement?.blur?.();
    const mascarado = mascararCpf(cpf);
    try {
      const corpo = { cpf, ...corpoContato(contato) };
      const { data } = await api.post("/cartas/bonus/registrar", corpo, { timeout: ESPERA_MS });
      if (data?.ok !== true) throw new Error("resposta inesperada");
      semResposta.current.delete(cpf);
      setResultado({
        tipo: "pode",
        titulo: "Pode entregar",
        motivo: "1 drink do post",
        detalhe: `CPF ${mascarado}`,
        nota: notaContato(contato, data),
      });
      onFeito();
    } catch (erro) {
      const falha = lerErro(erro);
      if (falha.incerto) {
        semResposta.current.add(cpf);
        setResultado({
          tipo: "espere",
          titulo: "Espere",
          motivo: "A conexão falhou. Não sabemos se foi gravado.",
          detalhe: "Tente de novo antes de entregar o drink.",
        });
      } else if (falha.codigo === "CPF_INVALIDO") {
        setErroCpf(falha.mensagem);
        setResultado(null);
      } else if (falha.codigo === "TELEFONE_INVALIDO") {
        setErroTelefone(MSG_INVALIDO);
        setResultado(null);
      } else if (falha.codigo === "BONUS_JA_USADO" && semResposta.current.has(cpf)) {
        setResultado({
          tipo: "espere",
          titulo: "Confira",
          motivo: falha.mensagem,
          detalhe: "Se foi você, agora há pouco, o registro valeu: entregue só 1 drink. Se não, não entregue.",
          final: true,
        });
      } else {
        const mensagem =
          falha.status === 401
            ? "Seu acesso expirou. Entre de novo no sistema."
            : falha.mensagem || "O sistema recusou. Chame o gerente.";
        setResultado({
          tipo: "nao",
          titulo: "Não entregar",
          motivo: mensagem,
        });
      }
    } finally {
      trava.current = false;
      setOcupado(false);
    }
  };

  return (
    <div className="space-y-6">
      <form onSubmit={enviar} className="space-y-4" noValidate>
        <p className="text-lg font-semibold text-stone-900">
          O cliente postou foto aqui na loja, com a localização, e marcou o EMAÚS? Ganha 1 drink na hora.
        </p>
        <div>
          <label htmlFor="carta-cpf" className={ROTULO}>
            CPF do cliente
          </label>
          <CampoCpf
            valor={cpf}
            desativado={ocupado}
            invalido={Boolean(erroCpf)}
            onMudar={(digitos) => {
              setCpf(digitos);
              setErroCpf(
                digitos.length === 11 && !cpfValido(digitos)
                  ? "Este CPF não existe. Confira os números com o cliente."
                  : ""
              );
            }}
          />
          <p id="carta-cpf-ajuda" className="mt-1 text-base text-stone-700">
            Vale 1 drink do post por CPF, de 25/12 a 15/01, além do drink da carta.
          </p>
        </div>
        <Aviso>{erroCpf}</Aviso>
        <CamposContato
          contato={contato}
          erro={erroTelefone}
          desativado={ocupado}
          onMudar={(novo) => {
            setContato(novo);
            setErroTelefone("");
          }}
        />
        <label className="flex min-h-[56px] items-center gap-3 rounded-xl border-2 border-stone-900 bg-white p-3 text-lg font-bold">
          <input
            type="checkbox"
            checked={viu}
            disabled={ocupado}
            onChange={(evento) => setViu(evento.target.checked)}
            className="h-7 w-7 shrink-0"
          />
          Vi o post com localização e marcação
        </label>
        <button
          type="submit"
          disabled={ocupado || !cpfValido(cpf) || !viu}
          className={BOTAO_ESCURO}
        >
          {ocupado ? "Registrando, aguarde..." : "Registrar drink do post"}
        </button>
      </form>
      {gerente && (
        <AcaoGerente
          titulo="Desfazer drink do post"
          explicacao="Use quando o drink do post foi registrado e não foi entregue."
          botao="Conferir antes de desfazer"
          onFeito={onFeito}
          limpar={() => {
            setCpfEstorno("");
            setMotivo("");
          }}
          preparar={() => {
            if (!cpfValido(cpfEstorno)) return { erro: "Confira o CPF." };
            if (motivo.trim().length < 3) return { erro: "Escreva o motivo." };
            return {
              dados: { cpf: cpfEstorno, motivo: motivo.trim() },
              pergunta: `Desfazer o drink do post do CPF ${mascararCpf(cpfEstorno)}?`,
              efeito: "Este CPF volta a poder ganhar o drink do post.",
              confirmar: "Sim, desfazer",
            };
          }}
          enviar={async (dados) => {
            const { data } = await api.post("/cartas/bonus/estornar", dados, { timeout: ESPERA_MS });
            if (data?.ok !== true) throw new Error("resposta inesperada");
            return "Desfeito. Este CPF pode ganhar de novo.";
          }}
          campos={
            <>
              <div>
                <label htmlFor="bonus-estorno-cpf" className={ROTULO}>
                  CPF do cliente
                </label>
                <input
                  id="bonus-estorno-cpf"
                  type="text"
                  inputMode="numeric"
                  autoComplete="off"
                  value={formatarCpf(cpfEstorno)}
                  onChange={(evento) => setCpfEstorno(soDigitos(evento.target.value).slice(0, 11))}
                  className={`${CAMPO} text-2xl font-bold tabular-nums`}
                />
              </div>
              <CampoMotivo id="bonus-estorno-motivo" valor={motivo} onMudar={setMotivo} />
            </>
          }
        />
      )}
      {resultado && (
        <TelaCheia
          key={`${resultado.titulo}-${resultado.motivo}`}
          tipo={resultado.tipo}
          titulo={resultado.titulo}
          motivo={resultado.motivo}
          detalhe={resultado.detalhe}
          nota={resultado.nota}
          ocupado={ocupado}
          acoes={
            resultado.tipo === "espere" && !resultado.final
              ? [
                  { texto: "Tentar de novo", fazer: () => enviar() },
                  { texto: "Sair sem entregar", fazer: limpar },
                ]
              : [
                  { texto: "Próximo cliente", fazer: limpar },
                  ...(resultado.tipo === "nao"
                    ? [{ texto: "Corrigir o CPF", fazer: () => setResultado(null) }]
                    : []),
                ]
          }
        />
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Contatos: quem aceitou receber promoções no WhatsApp                */
/* ------------------------------------------------------------------ */

function Contatos({ api, onFeito }) {
  const [contatos, setContatos] = useState(null);
  const [aviso, setAviso] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const [remover, setRemover] = useState(null); // telefone aguardando confirmação
  const [copiaManual, setCopiaManual] = useState("");
  const vivo = useRef(true);
  const trava = useRef(false);
  const confirmacao = useRef(null);

  const carregar = useCallback(async () => {
    setOcupado(true);
    try {
      const { data } = await api.get("/cartas/contatos", { timeout: ESPERA_MS });
      if (!Array.isArray(data?.contatos)) throw new Error("resposta inesperada");
      if (vivo.current) setContatos(data.contatos);
      return true;
    } catch (erro) {
      if (vivo.current) {
        setAviso({
          tipo: "errado",
          texto: lerErro(erro).mensagem || "Não consegui carregar os contatos. Veja a internet e tente de novo.",
        });
      }
      return false;
    } finally {
      if (vivo.current) setOcupado(false);
    }
  }, [api]);

  useEffect(() => {
    vivo.current = true;
    carregar();
    return () => {
      vivo.current = false;
    };
  }, [carregar]);

  useEffect(() => {
    if (remover) confirmacao.current?.focus();
  }, [remover]);

  const baixar = () => {
    const endereco = URL.createObjectURL(
      new Blob([montarCsv(contatos)], { type: "text/csv;charset=utf-8" })
    );
    const link = document.createElement("a");
    link.href = endereco;
    link.download = "contatos-emaus.csv";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(endereco), 10000);
  };

  const copiar = async () => {
    const numeros = contatos.map((c) => com55(c.telefone)).join("\n");
    try {
      await navigator.clipboard.writeText(numeros);
      if (!vivo.current) return;
      setCopiaManual("");
      setAviso({
        tipo: "certo",
        texto: contatos.length === 1 ? "1 número copiado." : `${contatos.length} números copiados.`,
      });
    } catch {
      if (!vivo.current) return;
      setCopiaManual(numeros);
      setAviso({ tipo: "errado", texto: "O navegador não deixou copiar. Selecione os números abaixo e copie." });
    }
  };

  const confirmarRemocao = async () => {
    if (trava.current) return;
    trava.current = true;
    setOcupado(true);
    setCopiaManual("");
    let novo;
    try {
      const { data } = await api.post(
        "/cartas/contatos/remover",
        { telefone: remover },
        { timeout: ESPERA_MS }
      );
      if (data?.ok !== true) throw new Error("resposta inesperada");
      novo = { tipo: "certo", texto: "Contato removido." };
    } catch (erro) {
      const falha = lerErro(erro);
      if (falha.codigo === "CONTATO_NAO_EXISTE") {
        novo = { tipo: "certo", texto: "Este contato já tinha sido removido." };
      } else if (falha.incerto) {
        novo = {
          tipo: "errado",
          texto: "A conexão falhou e não sabemos se foi removido. Atualize a lista e confira.",
        };
      } else {
        novo = { tipo: "errado", texto: falha.mensagem || "O sistema recusou. Nada foi removido." };
      }
    }
    trava.current = false;
    if (!vivo.current) return;
    setRemover(null);
    setAviso(novo);
    if (novo.tipo === "certo") {
      setContatos((lista) => lista.filter((c) => c.telefone !== remover));
      onFeito();
    }
    setOcupado(false);
  };

  return (
    <div className="space-y-5">
      {contatos && (
        <section className="space-y-3 rounded-2xl border-2 border-stone-900 bg-white p-5">
          <div>
            <p className="text-base font-bold text-stone-700">Contatos salvos</p>
            <p className="text-6xl font-black tabular-nums text-stone-900">{contatos.length}</p>
            <p className="mt-1 text-base text-stone-700">
              Só quem aceitou receber promoções. Se alguém pedir para sair, remova aqui.
            </p>
          </div>
          <button type="button" disabled={!contatos.length} onClick={baixar} className={BOTAO_ESCURO}>
            Baixar planilha (CSV)
          </button>
          <button type="button" disabled={!contatos.length} onClick={copiar} className={BOTAO_CLARO}>
            Copiar números
          </button>
        </section>
      )}
      <Aviso tipo={aviso?.tipo}>{aviso?.texto}</Aviso>
      {copiaManual && (
        <textarea
          readOnly
          rows={5}
          aria-label="Números para copiar"
          value={copiaManual}
          onFocus={(evento) => evento.target.select()}
          className={`${CAMPO} text-base tabular-nums`}
        />
      )}
      {contatos?.length === 0 && (
        <p className="text-base text-stone-700">Nenhum contato salvo ainda.</p>
      )}
      {contatos?.length > 0 && (
        <ul className="divide-y divide-stone-300 rounded-2xl border border-stone-400 bg-white">
          {contatos.map((c) => (
            <li key={c.telefone} className="p-4">
              <div className="flex items-center gap-3">
                <span className="min-w-0 flex-1 text-base text-stone-800">
                  <span className="block text-lg font-bold tabular-nums text-stone-900">
                    {formatarTelefone(c.telefone)}
                  </span>
                  {c.nome && <span className="block break-words">{c.nome}</span>}
                  <span className="block text-sm text-stone-600">
                    {[c.origem === "post" ? "Post" : "Carta", formatarQuando(c.aceito_em)]
                      .filter(Boolean)
                      .join(", ")}
                  </span>
                </span>
                {remover !== c.telefone && (
                  <button
                    type="button"
                    disabled={ocupado}
                    aria-label={`Remover ${formatarTelefone(c.telefone)}`}
                    onClick={() => {
                      setAviso(null);
                      setRemover(c.telefone);
                    }}
                    className="min-h-[48px] shrink-0 rounded-xl border-2 border-stone-900 bg-white px-3 text-base font-bold focus:outline-none focus-visible:ring-4 focus-visible:ring-sky-500"
                  >
                    Remover
                  </button>
                )}
              </div>
              {remover === c.telefone && (
                <div
                  ref={confirmacao}
                  tabIndex={-1}
                  role="group"
                  aria-label="Confirmação"
                  className="mt-3 space-y-3 rounded-xl border-4 border-stone-900 bg-amber-100 p-4 focus:outline-none"
                >
                  <p className="text-xl font-black text-stone-900">Remover este contato?</p>
                  <p className="text-base text-stone-900">
                    O número sai da lista. Não dá para desfazer. O drink registrado não muda.
                  </p>
                  <button
                    type="button"
                    disabled={ocupado}
                    onClick={() => setRemover(null)}
                    className={BOTAO_CLARO}
                  >
                    Voltar
                  </button>
                  <button
                    type="button"
                    disabled={ocupado}
                    onClick={confirmarRemocao}
                    className={BOTAO_ESCURO}
                  >
                    {ocupado ? "Removendo..." : "Sim, remover"}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      <button
        type="button"
        disabled={ocupado}
        onClick={async () => {
          setRemover(null);
          setCopiaManual("");
          if (await carregar()) setAviso(null);
        }}
        className={BOTAO_CLARO}
      >
        {ocupado ? "Aguarde..." : "Atualizar lista"}
      </button>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Página                                                              */
/* ------------------------------------------------------------------ */

export default function CartasPage({ api, usuario }) {
  const perfil = usuario?.role;
  const gerente = PERFIS_GERENTE.includes(perfil);
  // Sem o perfil em mãos, quem decide é o servidor.
  const permitido = !perfil || PERFIS_EQUIPE.includes(perfil);
  const [aba, setAba] = useState("ler");
  const [etapa, setEtapa] = useState("ler");
  const [resumo, setResumo] = useState(null);
  const [erroResumo, setErroResumo] = useState("");
  const [carregando, setCarregando] = useState(false);
  const pedidoResumo = useRef(0);

  const atualizarResumo = useCallback(async () => {
    pedidoResumo.current += 1;
    const meu = pedidoResumo.current;
    setCarregando(true);
    try {
      const { data } = await api.get("/cartas/resumo", { timeout: ESPERA_MS });
      if (meu !== pedidoResumo.current) return;
      if (typeof data?.total !== "number") throw new Error("resposta inesperada");
      setResumo({ ...data, ultimos: Array.isArray(data.ultimos) ? data.ultimos : [] });
      setErroResumo("");
    } catch (erro) {
      if (meu !== pedidoResumo.current) return;
      setErroResumo(
        lerErro(erro).mensagem || "Não consegui atualizar o resumo. Veja a internet e tente de novo."
      );
    } finally {
      if (meu === pedidoResumo.current) setCarregando(false);
    }
  }, [api]);

  useEffect(() => {
    if (permitido) atualizarResumo();
    return () => {
      pedidoResumo.current += 1;
    };
  }, [atualizarResumo, permitido]);

  if (!permitido) {
    return (
      <main className="mx-auto max-w-md p-4">
        <Aviso>Seu perfil não registra cartas. Peça para o caixa, o garçom ou o gerente.</Aviso>
      </main>
    );
  }

  const abas = [
    ["ler", "Ler carta"],
    ["bonus", "Bônus"],
    ["resumo", "Resumo"],
    ...(gerente
      ? [
          ["gerente", "Gerente"],
          ["contatos", "Contatos"],
        ]
      : []),
  ];

  return (
    <main className="min-h-full bg-stone-50 text-stone-900">
      <div className="mx-auto max-w-md px-4 pb-10 pt-4">
        <h1 className="text-2xl font-black">Carta aos de EMAÚS</h1>
        {/* No meio de um atendimento as abas somem, para ninguém perder o CPF digitado. */}
        {(aba !== "ler" || etapa === "ler") && (
          <nav aria-label="Seções" className="mt-3 flex flex-wrap gap-2">
            {abas.map(([chave, nome]) => (
              <button
                key={chave}
                type="button"
                aria-current={aba === chave ? "page" : undefined}
                onClick={() => {
                  setAba(chave);
                  if (chave !== "ler") atualizarResumo();
                }}
                className={`min-h-[48px] flex-1 basis-[30%] rounded-xl border-2 border-stone-900 px-2 text-base font-bold focus:outline-none focus-visible:ring-4 focus-visible:ring-sky-500 ${
                  aba === chave ? "bg-stone-900 text-white underline underline-offset-4" : "bg-white"
                }`}
              >
                {nome}
              </button>
            ))}
          </nav>
        )}
        <div className="mt-5">
          {aba === "ler" && (
            <Atendimento api={api} onEtapa={setEtapa} onRegistrou={atualizarResumo} />
          )}
          {aba === "bonus" && <Bonus api={api} gerente={gerente} onFeito={atualizarResumo} />}
          {aba === "resumo" && (
            <Resumo
              resumo={resumo}
              erro={erroResumo}
              carregando={carregando}
              onAtualizar={atualizarResumo}
            />
          )}
          {aba === "gerente" && gerente && (
            <Gerente api={api} resumo={resumo} onFeito={atualizarResumo} />
          )}
          {aba === "contatos" && gerente && <Contatos api={api} onFeito={atualizarResumo} />}
        </div>
      </div>
    </main>
  );
}
