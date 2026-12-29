// Gera build/pedir/index.html: o HTML do /pedir já sai do servidor com a identidade do EMAÚS.
// O iPhone usa o manifesto e o nome do HTML inicial ao "Adicionar à Tela de Início". Trocar as
// tags depois, pelo React, não bastava: o ícone abria o login do Gestor.
// O Render entrega pedir/index.html em /pedir porque o arquivo existe; para as telas de dentro
// (/pedir/acompanhar/...), veja a regra em docs/operacao.md.

// Endereço público da loja: troque só aqui quando o domínio mudar (a prévia de link exige URL completa).
const URL_BASE = 'https://gestorresto.com.br';

const TROCAS = [
  [/(<link rel="manifest" href=")[^"]*"/g, '/pedir-manifest.json'],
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
  ['property', 'og:url', `${URL_BASE}/pedir`],
  ['property', 'og:title', 'EMAÚS Hamburgueria – Peça online'],
  ['property', 'og:description', 'Veja o cardápio e faça seu pedido.'],
  ['property', 'og:image', `${URL_BASE}/pedir-icones/previa-link.png`],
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

function htmlDaLoja(html) {
  const trocado = TROCAS.reduce((h, [padrao, valor]) => trocar(h, padrao, (_, antes) => `${antes}${valor}"`), html);
  return trocar(trocar(trocado, /<title>[^<]*<\/title>/g, () => '<title>EMAÚS · Cardápio</title>'), /<\/head>/g, () => `${ICONES}${PREVIA}</head>`);
}

class HtmlDaLojaPlugin {
  apply(compiler) {
    const { Compilation, sources } = compiler.webpack;
    compiler.hooks.thisCompilation.tap('HtmlDaLoja', (compilation) => {
      // Depois do HtmlWebpackPlugin, que emite o index.html em OPTIMIZE_INLINE.
      compilation.hooks.processAssets.tap({ name: 'HtmlDaLoja', stage: Compilation.PROCESS_ASSETS_STAGE_REPORT }, () => {
        const pagina = compilation.getAsset('index.html');
        if (!pagina) { compilation.errors.push(new Error('html-da-loja: index.html não foi gerado')); return; }
        try {
          compilation.emitAsset('pedir/index.html', new sources.RawSource(htmlDaLoja(pagina.source.source().toString())));
        } catch (e) { compilation.errors.push(e); }
      });
    });
  }
}

module.exports = { HtmlDaLojaPlugin, htmlDaLoja, URL_BASE };
