// Câmera que lê o QR da nota. Usa o leitor do próprio aparelho quando existe (Android),
// que é o mais rápido e lê também o código de barras da NF-e; senão, jsQR (iPhone).
import React, { useEffect, useRef, useState } from 'react';
import jsQR from 'jsqr';
import { Button } from './ui/button';

const INTERVALO_MS = 70;

async function leitorDoAparelho() {
  try {
    const formatos = await window.BarcodeDetector.getSupportedFormats();
    if (!formatos.includes('qr_code')) return null;
    return new window.BarcodeDetector({ formats: ['qr_code', 'code_128'].filter((f) => formatos.includes(f)) });
  } catch {
    return null;
  }
}

// onTexto devolve true quando aceitou a leitura: a câmera desliga na hora.
export default function NotaScanner({ onTexto, onFalha }) {
  const videoRef = useRef(null);
  const trilhaRef = useRef(null);
  const chamadas = useRef({});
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
    let volta = 0;
    let nativo = null;
    const tela = document.createElement('canvas');
    const pincel = tela.getContext('2d', { willReadFrequently: true });
    const video = videoRef.current;

    const desligar = () => {
      vivo = false;
      clearTimeout(relogio);
      clearTimeout(dica);
      fluxo?.getTracks().forEach((t) => t.stop());
      if (video) video.srcObject = null;
      trilhaRef.current = null;
    };

    // Alterna o quadro inteiro com o centro ampliado: o QR da nota é pequeno e denso.
    const lerComJsQr = () => {
      const menor = Math.min(video.videoWidth, video.videoHeight);
      const lado = volta % 2 ? menor : Math.round(menor * 0.6);
      const saida = Math.min(lado, 900);
      tela.width = saida;
      tela.height = saida;
      pincel.drawImage(video, (video.videoWidth - lado) / 2, (video.videoHeight - lado) / 2, lado, lado, 0, 0, saida, saida);
      const lido = jsQR(pincel.getImageData(0, 0, saida, saida).data, saida, saida, { inversionAttempts: 'dontInvert' });
      return lido?.data ? [lido.data] : [];
    };

    const olhar = async () => {
      if (!vivo) return;
      if (video.videoWidth && video.readyState >= 2) {
        volta += 1;
        let textos = [];
        try {
          textos = nativo ? (await nativo.detect(video)).map((c) => c.rawValue) : lerComJsQr();
        } catch {
          nativo = null; // o leitor do aparelho falhou: segue com o jsQR
        }
        if (!vivo) return;
        if (textos.some((t) => t && chamadas.current.onTexto(t))) {
          desligar();
          return;
        }
      }
      relogio = setTimeout(olhar, INTERVALO_MS);
    };

    (async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        chamadas.current.onFalha('indisponivel');
        return;
      }
      try {
        const [leitor, novo] = await Promise.all([
          leitorDoAparelho(),
          navigator.mediaDevices.getUserMedia({
            audio: false,
            video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } },
          }),
        ]);
        if (!vivo) {
          novo.getTracks().forEach((t) => t.stop());
          return;
        }
        nativo = leitor;
        fluxo = novo;
        const [trilha] = novo.getVideoTracks();
        trilhaRef.current = trilha;
        trilha.onended = () => vivo && chamadas.current.onFalha('indisponivel');
        const pode = trilha.getCapabilities?.() || {};
        setTemLuz(Boolean(pode.torch));
        if (pode.focusMode?.includes('continuous')) {
          trilha.applyConstraints({ advanced: [{ focusMode: 'continuous' }] }).catch(() => {});
        }
        video.srcObject = novo;
        await video.play();
        if (!vivo) return;
        setPronta(true);
        dica = setTimeout(() => setDemorou(true), 7000);
        olhar();
      } catch (erro) {
        if (!vivo) return;
        desligar();
        chamadas.current.onFalha(['NotAllowedError', 'SecurityError'].includes(erro?.name) ? 'negada' : 'indisponivel');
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
      <div className="relative mx-auto aspect-square w-full max-w-md overflow-hidden rounded-xl bg-black">
        <video ref={videoRef} muted playsInline aria-label="Imagem da câmera" className="h-full w-full object-cover" />
        <div className="pointer-events-none absolute inset-[18%] rounded-xl border-4 border-white" />
        {!pronta && (
          <p className="absolute inset-0 flex items-center justify-center bg-black p-6 text-center font-semibold text-white">
            Abrindo a câmera. Se o celular perguntar, toque em Permitir.
          </p>
        )}
        {temLuz && (
          <Button type="button" variant="secondary" className="absolute bottom-3 right-3 h-11" onClick={alternarLuz}>
            {luz ? 'Apagar luz' : 'Acender luz'}
          </Button>
        )}
      </div>
      <p className="mt-2 text-center text-sm font-medium" role="status">
        {demorou
          ? 'Não leu? Alise o papel, chegue mais perto ou digite a chave.'
          : 'Aponte para o QR no fim da nota'}
      </p>
    </div>
  );
}
