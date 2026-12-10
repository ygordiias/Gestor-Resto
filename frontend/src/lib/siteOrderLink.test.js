import { siteTrackingLink, siteWhatsAppMessage, trackingLinkFromToken } from './siteOrderLink';

const ORIGEM = 'https://gestorresto.com.br';
const TOKEN = 'Abc_def-123456789012345';
const site = { origin: 'web', order_code: 'EM-0007', tracking_token: TOKEN };

test('link usa o código secreto, nunca o EM-0001', () => {
  const link = siteTrackingLink(site, ORIGEM);
  expect(link).toBe(`${ORIGEM}/cliente/acompanhar/${TOKEN}`);
  expect(link).not.toContain('EM-0007');
});

test('sem link para pedido que não é do site ou não tem código secreto', () => {
  expect(siteTrackingLink({ ...site, origin: undefined, platform: 'other' }, ORIGEM)).toBeNull();
  expect(siteTrackingLink({ ...site, external_source: 'nostfood', origin: 'nostfood' }, ORIGEM)).toBeNull();
  expect(siteTrackingLink({ origin: 'web', order_code: 'EM-0001' }, ORIGEM)).toBeNull(); // pedido antigo
  expect(siteTrackingLink(null, ORIGEM)).toBeNull();
  expect(trackingLinkFromToken('', ORIGEM)).toBeNull();
});

test('mensagem do WhatsApp leva o link de acompanhar', () => {
  const pedido = { order_code: 'EM-0007', total: 70, delivery_type: 'delivery',
    items: [{ quantity: 2, name: 'Sansão' }] };
  const link = trackingLinkFromToken(TOKEN, ORIGEM);
  const msg = siteWhatsAppMessage(pedido, link);
  expect(msg).toBe(`Pedido *EM-0007*\n\n2x Sansão\n\nTotal: *R$ 70.00*\nEntrega: Delivery\nAcompanhar: ${link}`);
  expect(siteWhatsAppMessage(pedido, null)).not.toContain('Acompanhar');
});
