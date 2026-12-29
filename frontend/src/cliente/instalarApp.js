// Instalar o /pedir como app do EMAÚS (public/pedir-manifest.json).
// Android/computador: o Chrome avisa que dá para instalar (beforeinstallprompt) e o botão usa esse aviso.
// iPhone: não existe esse aviso; a tela mostra o caminho pelo menu Compartilhar.
import { LOJA } from './rotas';

const naLoja = () => new RegExp(`^${LOJA}(/|$)`).test(window.location.pathname);

let convite = null;
const ouvintes = new Set();
const mudar = (novo) => { convite = novo; ouvintes.forEach(fn => fn()); };

// O aviso pode chegar antes de a tela montar: escuta desde o carregamento do arquivo.
// Fora da loja o Gestor segue com o convite normal do navegador.
window.addEventListener('beforeinstallprompt', (e) => {
  if (!naLoja()) return;
  e.preventDefault();
  mudar(e);
});
window.addEventListener('appinstalled', () => mudar(null));

export const lerConvite = () => convite;
export function aoMudarConvite(fn) { ouvintes.add(fn); return () => ouvintes.delete(fn); }

// O convite só vale uma vez: se a pessoa recusar, o Chrome manda outro quando quiser.
export async function instalar() {
  const atual = convite;
  if (!atual) return;
  mudar(null);
  await atual.prompt();
}

export const jaInstalado = () => window.navigator.standalone === true
  || !!window.matchMedia?.('(display-mode: standalone)')?.matches;

// O iPad se apresenta como Mac, mas tem tela de toque. O navegador de dentro do Instagram e do
// Facebook não tem "Adicionar à Tela de Início": lá a dica não aparece.
export function ehIphone({ userAgent = '', platform = '', maxTouchPoints = 0 } = window.navigator) {
  if (/Instagram|FBAN|FBAV/i.test(userAgent)) return false;
  return /iPhone|iPad|iPod/i.test(userAgent) || (platform === 'MacIntel' && maxTouchPoints > 1);
}
