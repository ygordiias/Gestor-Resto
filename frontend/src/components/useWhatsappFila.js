import { useEffect, useState } from 'react';
import { toast } from 'sonner';
import api from '../lib/api';
import { playNotificationSound } from '../lib/socket';

export const INTERVALO_MS = 15000;

// O Layout é montado de novo a cada página: o último total fica fora do componente para o
// aviso sair uma vez só por cliente novo na fila, e não a cada troca de tela.
let ultimoTotal = null;
export const esquecerFila = () => { ultimoTotal = null; };

/** Conversas do WhatsApp esperando atendente. Avisa (som + mensagem) quando a fila cresce. */
export default function useWhatsappFila(ativo, abrirAtendimento) {
  const [total, setTotal] = useState(ultimoTotal || 0);
  useEffect(() => {
    if (!ativo) return undefined;
    let vivo = true;
    const ler = async () => {
      try {
        const res = await api.get('/whatsapp/status');
        if (!vivo) return;
        const novo = res.data?.aguardando || 0;
        if (novo > (ultimoTotal || 0)) {
          playNotificationSound();
          toast.warning(novo === 1 ? 'Um cliente espera atendente no WhatsApp' : `${novo} clientes esperam atendente no WhatsApp`, {
            id: 'whatsapp-fila', duration: 15000, action: { label: 'Atender', onClick: abrirAtendimento },
          });
        }
        ultimoTotal = novo;
        setTotal(novo);
      } catch {
        // Sem conexão: tenta de novo na próxima volta.
      }
    };
    ler();
    const timer = setInterval(ler, INTERVALO_MS);
    return () => { vivo = false; clearInterval(timer); };
  }, [ativo]); // eslint-disable-line react-hooks/exhaustive-deps
  return total;
}
