// /privacidade: política de privacidade dos pedidos online, das reservas e do WhatsApp (RASCUNHO, mesmo texto de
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
          <p>Pedidos online, reservas de mesa, atendimento pelo WhatsApp e promoção das cartas</p>
        </div>
      </header>
      <main className="rsv-wrap rsv-policy">
        <p className="rsv-draft">Versão de rascunho (2026-12), em revisão.</p>

        <h2>Quem somos</h2>
        <p>EMAÚS, hamburgueria em São Carlos/SP. Somos os responsáveis pelos dados dos pedidos online, das
          reservas, do atendimento pelo WhatsApp e da promoção das cartas.</p>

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

        <h2>Cupons e pontos</h2>
        <p>Quando você usa um cupom ou cria sua conta de pontos, guardamos seu telefone para contar o uso do cupom
          e o seu saldo, com o nome que você informar. O PIN fica guardado de forma codificada: nem a equipe vê.
          Não usamos esse telefone para propaganda. Esses dados ficam até você pedir para apagar a conta, pelo
          WhatsApp do EMAÚS.</p>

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

        <h2>Atendimento pelo WhatsApp</h2>
        <p>Quando você manda mensagem para o WhatsApp do EMAÚS, quem responde primeiro é um atendente virtual
          (um robô). Para falar com uma pessoa, escreva "atendente".</p>
        <p><strong>O que guardamos:</strong> seu primeiro nome (o do seu perfil no WhatsApp), seu número e o texto
          das mensagens da conversa. Usamos só para atender você e, se você perguntar, informar como está o seu
          pedido. Só a gerência e o caixa do EMAÚS veem as conversas.</p>
        <p><strong>Por quanto tempo:</strong> cada mensagem é apagada depois de 30 dias. Seu nome e seu número são
          apagados 30 dias depois da última mensagem da conversa.</p>
        <p><strong>Cartão e CPF:</strong> não pedimos esses dados pelo WhatsApp. Se você escrever um número de cartão
          ou um CPF, o sistema retira esse número antes de guardar a mensagem.</p>
        <p><strong>Inteligência artificial:</strong> a maioria das respostas vem de regras prontas, sem inteligência
          artificial. Só as mensagens que essas regras não sabem responder podem ser enviadas a um serviço de
          inteligência artificial, que ajuda a escrever a resposta. Vai só o texto da mensagem, sem cartão nem CPF,
          sem seu nome de perfil e sem seu número.</p>
        <p>As mensagens passam pelo WhatsApp, que é da empresa Meta e tem a própria política de privacidade.</p>

        <h2>Promoção Carta aos de EMAÚS</h2>
        <p><strong>O que é:</strong> quem traz a carta impressa à loja, ou posta uma foto na loja com a
          localização e marca o EMAÚS, ganha um drink. Vale de 25/12/2026 a 15/01/2027.</p>
        <p><strong>CPF:</strong> pedimos só para garantir um drink por pessoa em cada ação. Não guardamos o CPF
          completo: ele vira um código, e ficam visíveis só 6 dos 11 números, para a equipe conferir.</p>
        <p><strong>Telefone:</strong> é opcional e não muda o seu direito ao drink. Só guardamos, com seu nome
          se você quiser dizer, quando você aceita receber promoções do EMAÚS pelo WhatsApp. Fica em uma lista à
          parte, sem o CPF e sem o número da carta.</p>
        <p><strong>Por quanto tempo:</strong> o telefone e o nome dessa lista ficam até você pedir para sair. Os
          prazos de 30 e de 90 dias desta página são dos pedidos, das reservas e das conversas, não desta
          lista.</p>
        <p><strong>Como sair:</strong> mande uma mensagem para o WhatsApp do EMAÚS, (16) 97604-8683, quando
          quiser, e apagamos seu telefone da lista.</p>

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
