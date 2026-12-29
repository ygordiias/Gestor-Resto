// Gera build/pedir/index.html: o HTML do /pedir já sai do servidor com a identidade do EMAÚS.
// O iPhone usa o manifesto e o nome do HTML inicial ao "Adicionar à Tela de Início". Trocar as
// tags depois, pelo React, não bastava: o ícone abria o login do Gestor.
// O Render só entrega este arquivo em /pedir e /pedir/... com as regras de docs/operacao.md.
// No site só da loja ("npm run build:loja"), o próprio index.html já é o do EMAÚS: em "/" o Render
// sempre entrega o index.html, e nenhuma regra muda isso.
const { DOMINIO_DO_CLIENTE, SITE_SO_DA_LOJA, URL_DA_LOJA } = require('../../src/lib/enderecoDaLoja');
const destino = require('./destino');

const TROCAS = [
  [/(<meta name="apple-mobile-web-app-title" content=")[^"]*"/g, 'EMAÚS'],
  [/(<meta name="apple-mobile-web-app-status-bar-style" content=")[^"]*"/g, 'default'],
  [/(<meta name="theme-color" content=")[^"]*"/g, '#FFFAF5'],
  [/(<meta name="description" content=")[^"]*"/g, 'Cardápio e pedidos do EMAÚS'],
];
const ICONES = '<link rel="apple-touch-icon" href="/pedir-icones/apple-touch-icon.png"/>'
  + [16, 32, 48].map(n => `<link rel="icon" type="image/png" sizes="${n}x${n}" href="/pedir-icones/favicon-${n}.png"/>`).join('');

// Prévia do link no WhatsApp, Instagram etc. Esses robôs não rodam JavaScript.
const PREVIA = [
  ['property', 'og:type', 'website'],
  ['property', 'og:site_name', 'EMAÚS Hamburgueria'],
  ['property', 'og:locale', 'pt_BR'],
  ['property', 'og:url', `${URL_DA_LOJA}/`],
  ['property', 'og:title', 'EMAÚS Hamburgueria – Peça online'],
  ['property', 'og:description', 'Veja o cardápio e faça seu pedido.'],
  ['property', 'og:image', new URL('/pedir-icones/previa-link.png', URL_DA_LOJA).href],
  ['property', 'og:image:type', 'image/png'],
  ['property', 'og:image:width', '1200'],
  ['property', 'og:image:height', '630'],
  ['property', 'og:image:alt', 'EMAÚS Hamburgueria'],
  ['name', 'twitter:card', 'summary_large_image'],
].map(([chave, nome, valor]) => `<meta ${chave}="${nome}" content="${valor}"/>`).join('');

// Se o index.html mudar e uma tag não for achada, o build falha: melhor que publicar o /pedir como Gestor.
function trocar(html, padrao, novo) {
  const vezes = (html.match(padrao) || []).length;
  if (vezes !== 1) throw new Error(`html-da-loja: esperava 1 vez ${padrao}, achei ${vezes}`);
  return html.replace(padrao, novo);
}

function htmlDaLoja(html, manifesto = '/pedir-manifest.json') {
  const trocas = [[/(<link rel="manifest" href=")[^"]*"/g, manifesto], ...TROCAS];
  const trocado = trocas.reduce((h, [padrao, valor]) => trocar(h, padrao, (_, antes) => `${antes}${valor}"`), html);
  return trocar(trocar(trocado, /<title>[^<]*<\/title>/g, () => '<title>EMAÚS · Cardápio</title>'), /<\/head>/g, () => `${ICONES}${PREVIA}</head>`);
}

// __trocandoDePagina: src/index.js não monta o app numa página que já está saindo.
function comTrocaDeDominio(html, htmlDoGestor) {
  const script = `<script>(function(){var d=(${destino.toString()})(window.location,${JSON.stringify(DOMINIO_DO_CLIENTE)},${htmlDoGestor});`
    + 'if(d){window.__trocandoDePagina=true;window.location.replace(d);}})();</script>';
  return trocar(html, /<head>/g, () => `<head>${script}`);
}

// Os HTML publicados, a partir do index.html do build.
const paginas = (html, soDaLoja = SITE_SO_DA_LOJA) => (soDaLoja
  ? { 'index.html': comTrocaDeDominio(htmlDaLoja(html, '/emaus-manifest.json'), false) }
  : { 'index.html': comTrocaDeDominio(html, true), 'pedir/index.html': comTrocaDeDominio(htmlDaLoja(html), false) });

class HtmlDaLojaPlugin {
  apply(compiler) {
    const { Compilation, sources } = compiler.webpack;
    compiler.hooks.thisCompilation.tap('HtmlDaLoja', (compilation) => {
      // Depois do HtmlWebpackPlugin, que emite o index.html em OPTIMIZE_INLINE.
      compilation.hooks.processAssets.tap({ name: 'HtmlDaLoja', stage: Compilation.PROCESS_ASSETS_STAGE_REPORT }, () => {
        const pagina = compilation.getAsset('index.html');
        if (!pagina) { compilation.errors.push(new Error('html-da-loja: index.html não foi gerado')); return; }
        try {
          const { 'index.html': raiz, ...outras } = paginas(pagina.source.source().toString());
          compilation.updateAsset('index.html', new sources.RawSource(raiz));
          Object.entries(outras).forEach(([nome, html]) => compilation.emitAsset(nome, new sources.RawSource(html)));
        } catch (e) { compilation.errors.push(e); }
      });
    });
  }
}

module.exports = { HtmlDaLojaPlugin, htmlDaLoja, paginas };
