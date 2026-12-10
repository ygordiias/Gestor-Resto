import React from 'react';
import { Link2 } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from './ui/button';
import { siteTrackingLink } from '../lib/siteOrderLink';

// Caixa: copia o link de acompanhar para mandar ao cliente que pediu pelo WhatsApp.
export default function CopySiteOrderLink({ order }) {
  const link = siteTrackingLink(order);
  if (!link) return null;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link);
      toast.success('Link do pedido copiado. Cole na conversa do cliente.');
    } catch {
      // Sem acesso à área de transferência (navegador antigo ou sem HTTPS): mostra para copiar à mão.
      window.prompt('Copie o link do pedido:', link);
    }
  };

  return (
    <Button variant="outline" size="sm" className="w-full" onClick={copy} data-testid="copy-site-order-link">
      <Link2 className="h-4 w-4 mr-2" />
      Copiar link do pedido
    </Button>
  );
}
