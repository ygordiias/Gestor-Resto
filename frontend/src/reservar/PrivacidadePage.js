// /privacidade: política de privacidade dos pedidos online e das reservas (RASCUNHO, mesmo texto de
// docs/comercial/politica-de-privacidade.md). Ao mudar o texto, mude os dois e
// PRIVACY_POLICY_VERSION no backend.
import React, { useEffect } from 'react';
import './reservar.css';

export default function PrivacidadePage() {
  useEffect(() => { document.title = 'Política de privacidade | EMAÚS'; }, []);
  return (
    <div className="rsv">
      <header className="rsv-head" style={{ paddingBottom: 28 }}>
        <div className="rsv-wrap">
          <h1>Política de privacidade <span className="rsv-mus">EMAÚS</span></h1>
          <p>Pedidos online e reservas de mesa</p>
        </div>
      </header>
      <main className="rsv-wrap rsv-policy">
        <p className="rsv-draft">Versão de rascunho (2026-12), em revisão.</p>

        <h2>Quem somos</h2>
        <p>EMAÚS, hamburgueria em São Carlos/SP. Somos os responsáveis pelos dados dos pedidos online e das
          reservas.</p>

        <h2>Pedidos online</h2>
        <p><strong>O que pedimos:</strong> seu nome e um telefone (de preferência WhatsApp), além do endereço
          quando o pedido é para entrega.</p>
        <p><strong>Para que usamos o telefone:</strong> só para falar com você sobre o pedido, como confirmar um
          item, avisar de um atraso ou achar o endereço. Não usamos para propaganda.</p>
        <p><strong>Quem vê:</strong> só a gerência e o caixa do EMAÚS veem seu telefone. Ele não aparece para a
          cozinha nem no link de acompanhar o pedido.</p>
        <p><strong>Por quanto tempo:</strong> o telefone e o endereço são apagados 90 dias depois do pedido. Seu
          nome, os itens e os valores ficam no histórico de vendas do restaurante. Você pode pedir para apagar
          antes, pelo WhatsApp do EMAÚS.</p>
        <p><strong>No seu aparelho:</strong> se você deixar marcado "Lembrar meus dados neste aparelho", nome,
          telefone e endereço ficam salvos no seu navegador para o próximo pedido.
          O número e o link dos seus 3 últimos pedidos ficam por até 24 horas, para você acompanhar. "Esquecer meus
          dados e pedidos neste aparelho" apaga tudo isso.</p>

        <h2>Quais dados pedimos</h2>
        <p>Na página de reservas: nome e telefone (WhatsApp), além de data, horário, número de pessoas,
          ambiente e observações que você escrever.</p>
        <p>Por segurança, para evitar abuso automático do formulário, registramos por até 1 hora um código
          gerado a partir do endereço de internet (IP) de quem envia. Não guardamos o IP em si.</p>

        <h2>Para que usamos</h2>
        <p>Só para gerenciar a sua reserva: confirmar, avisar mudanças ou atraso e organizar o salão. Não usamos
          esses dados para propaganda e não vendemos nem repassamos para outras empresas.</p>

        <h2>Quem vê</h2>
        <p>Só a equipe do EMAÚS (gerência, caixa e atendimento), pelo sistema interno. Os dados ficam em
          servidores contratados pelo restaurante para rodar o sistema.</p>

        <h2>Por quanto tempo</h2>
        <p>Até 90 dias depois da data da reserva. Depois disso, nome, telefone e observações são apagados e ficam
          só números para estatística (data, horário, pessoas, ambiente).</p>

        <h2>Seus direitos</h2>
        <p>Você pode pedir para ver, corrigir ou apagar seus dados, ou tirar o consentimento, pelo WhatsApp do EMAÚS.</p>

        <h2>Observações</h2>
        <p>Não escreva nas observações informações sensíveis além do necessário para a reserva, como
          "cadeira de bebê" ou "aniversário".</p>

        <p><a href="/reservar">← Voltar para as reservas</a></p>
      </main>
    </div>
  );
}
