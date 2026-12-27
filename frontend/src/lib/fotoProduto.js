// Foto do produto tirada do celular: corrige a orientação, reduz e comprime
// antes de enviar (backend: POST /products/imagem, máx. 500 KB).
export const LADO_MAX = 1500;
export const BYTES_MAX = 490 * 1000; // folga sobre o limite de 500 KB do servidor
const ARQUIVO_MAX = 40 * 1024 * 1024;

export const MSG = {
  tipo: 'Esse arquivo não é uma foto. Escolha uma imagem (JPG, PNG ou WEBP).',
  tamanho: 'Essa foto é grande demais (mais de 40 MB). Escolha outra.',
  abrir: 'Não deu para abrir essa foto neste aparelho. Tente tirar outra ou salvar como JPG.',
  reduzir: 'Não deu para reduzir essa foto. Tente outra.',
};

// Lado maior em até `max`, sem aumentar foto pequena.
export function tamanhoReduzido(largura, altura, max = LADO_MAX) {
  const escala = Math.min(1, max / Math.max(largura, altura));
  return { largura: Math.max(1, Math.round(largura * escala)), altura: Math.max(1, Math.round(altura * escala)) };
}

export const bytesDoDataUrl = (url) => {
  const base64 = String(url).split(',')[1] || '';
  return Math.floor((base64.length * 3) / 4) - (base64.match(/=*$/)[0].length);
};

// O navegador aplica a orientação da câmera (EXIF) ao abrir a foto em <img>.
function abrir(arquivo) {
  return new Promise((resolve, reject) => {
    const endereco = URL.createObjectURL(arquivo);
    const img = new Image();
    img.onload = () => resolve({ img, soltar: () => URL.revokeObjectURL(endereco) });
    img.onerror = () => { URL.revokeObjectURL(endereco); reject(new Error(MSG.abrir)); };
    img.src = endereco;
  });
}

function desenhar(img, max) {
  const { largura, altura } = tamanhoReduzido(img.naturalWidth, img.naturalHeight, max);
  const canvas = document.createElement('canvas');
  canvas.width = largura;
  canvas.height = altura;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error(MSG.reduzir);
  ctx.imageSmoothingQuality = 'high';
  return { canvas, ctx, largura, altura };
}

// Navegador que não gera webp devolve png: aí sai em jpeg, com fundo branco.
function comprimir(img, max, qualidade) {
  const { canvas, ctx, largura, altura } = desenhar(img, max);
  ctx.drawImage(img, 0, 0, largura, altura);
  const webp = canvas.toDataURL('image/webp', qualidade);
  if (webp.startsWith('data:image/webp')) return webp;
  ctx.globalCompositeOperation = 'destination-over';
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, largura, altura);
  return canvas.toDataURL('image/jpeg', qualidade);
}

// Arquivo escolhido -> "data:image/webp;base64,..." pronto para enviar.
export async function prepararFoto(arquivo) {
  // Alguns celulares mandam a foto sem o tipo preenchido; aí quem decide é a abertura.
  if (arquivo.type && !arquivo.type.startsWith('image/')) throw new Error(MSG.tipo);
  if (arquivo.size > ARQUIVO_MAX) throw new Error(MSG.tamanho);
  const { img, soltar } = await abrir(arquivo);
  try {
    if (!img.naturalWidth || !img.naturalHeight) throw new Error(MSG.abrir);
    for (const [max, qualidade] of [[LADO_MAX, 0.8], [LADO_MAX, 0.65], [LADO_MAX, 0.5], [1200, 0.5], [900, 0.5]]) {
      const dados = comprimir(img, max, qualidade);
      if (dados.startsWith('data:image/') && bytesDoDataUrl(dados) <= BYTES_MAX) return dados;
    }
    throw new Error(MSG.reduzir);
  } finally {
    soltar();
  }
}

// Mensagem para quem está enviando, sem código técnico.
export function erroDoEnvio(e) {
  if (!e?.response) {
    if (e?.isAxiosError || e?.code) return 'A foto não foi enviada: sem conexão com o servidor. Confira a internet e tente de novo.';
    return e?.message || MSG.reduzir;
  }
  const { status, data } = e.response;
  if (typeof data?.detail === 'string' && status !== 404) return data.detail;
  if (status === 413) return 'A foto ficou grande demais para o servidor. Tente outra.';
  if (status === 403) return 'Só o administrador pode enviar foto.';
  if (status === 404) return 'O servidor ainda não aceita envio de foto. Atualize o sistema ou use o link da imagem.';
  return 'O servidor não aceitou a foto. Tente de novo.';
}
