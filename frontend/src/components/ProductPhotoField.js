// Cardápio › editar produto: foto do produto por link ou enviada da galeria/câmera.
import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Camera, CheckCircle2, ImagePlus, Loader2, X } from 'lucide-react';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { productImageUrl, productsAPI } from '../lib/api';
import { erroDoEnvio, prepararFoto } from '../lib/fotoProduto';

export default function ProductPhotoField({ value, onChange, onBusyChange }) {
  const galeria = useRef(null);
  const camera = useRef(null);
  const naTela = useRef(true);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState('');
  const [enviada, setEnviada] = useState(false);
  const [linkQuebrado, setLinkQuebrado] = useState(false);

  // Formulário fechado no meio do envio: a foto não pode cair em outro produto.
  useEffect(() => {
    naTela.current = true;
    return () => { naTela.current = false; };
  }, []);
  useEffect(() => { setLinkQuebrado(false); }, [value]);

  const ocupar = (sim) => { setEnviando(sim); onBusyChange?.(sim); };

  const escolher = async (evento) => {
    const arquivo = evento.target.files?.[0];
    evento.target.value = ''; // permite escolher a mesma foto de novo
    if (!arquivo || enviando) return;
    setErro('');
    setEnviada(false);
    ocupar(true);
    try {
      const { data } = await productsAPI.uploadImage(await prepararFoto(arquivo));
      if (!naTela.current) return;
      if (!data?.id) throw new Error('O servidor não devolveu a foto. Tente de novo.');
      onChange(productImageUrl(data.id));
      setEnviada(true);
    } catch (e) {
      if (naTela.current) setErro(erroDoEnvio(e));
    } finally {
      if (naTela.current) ocupar(false);
      else onBusyChange?.(false);
    }
  };

  return (
    <div className="space-y-2" data-testid="product-photo-field">
      <Label htmlFor="product-image-url">URL da Imagem</Label>
      <Input
        id="product-image-url"
        value={value}
        disabled={enviando}
        onChange={(e) => { setEnviada(false); setErro(''); onChange(e.target.value); }}
        placeholder="https://..."
        data-testid="product-image-url"
      />
      <input ref={galeria} type="file" accept="image/*" className="hidden" onChange={escolher}
        data-testid="product-photo-file" aria-label="Escolher foto" />
      <input ref={camera} type="file" accept="image/*" capture="environment" className="hidden" onChange={escolher}
        data-testid="product-photo-camera-file" aria-label="Tirar foto" />
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" className="h-11" disabled={enviando}
          onClick={() => galeria.current?.click()} data-testid="product-photo-btn">
          {enviando ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <ImagePlus className="h-4 w-4 mr-2" />}
          {enviando ? 'Enviando foto...' : 'Enviar foto'}
        </Button>
        {/* No computador a câmera não abre: o botão fica só no celular e no tablet. */}
        <Button type="button" variant="outline" className="h-11 lg:hidden" disabled={enviando}
          onClick={() => camera.current?.click()} data-testid="product-photo-camera-btn">
          <Camera className="h-4 w-4 mr-2" />Tirar foto
        </Button>
      </div>
      {erro && (
        <p role="alert" className="flex items-start gap-2 text-sm font-medium text-destructive" data-testid="product-photo-error">
          <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />{erro}
        </p>
      )}
      {value && !linkQuebrado && (
        <div className="relative w-full max-w-[16rem]">
          <img src={value} alt="Prévia da foto do produto" onError={() => setLinkQuebrado(true)}
            className="w-full aspect-[4/3] rounded-md border object-cover" data-testid="product-photo-preview" />
          <Button type="button" variant="secondary" size="sm" className="absolute right-2 top-2" disabled={enviando}
            onClick={() => { setEnviada(false); onChange(''); }} data-testid="product-photo-remove">
            <X className="h-4 w-4 mr-1" />Tirar
          </Button>
        </div>
      )}
      {value && linkQuebrado && (
        <p className="flex items-start gap-2 text-sm" data-testid="product-photo-broken">
          <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />A foto deste link não abriu. Confira o link ou envie a foto.
        </p>
      )}
      {enviada && (
        <p role="status" className="flex items-start gap-2 text-sm font-medium" data-testid="product-photo-ok">
          <CheckCircle2 className="h-4 w-4 mt-0.5 shrink-0" />Foto enviada. Toque em Salvar para ela aparecer no site.
        </p>
      )}
    </div>
  );
}
