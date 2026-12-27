// PR 3: telas da pessoa em caixas de marcar, agrupadas por área.
// Cada caixa mostra de onde vem: do modelo, liberada à mão ou retirada à mão.
// O que quem está logado não pode mexer (posso_liberar) fica travado.
import React from 'react';
import { RotateCcw } from 'lucide-react';
import { alternar, marcado, origem } from '../lib/permissoes';
import { Button } from './ui/button';

const SELO = {
  modelo: { texto: 'do modelo', classe: 'bg-muted text-muted-foreground' },
  liberado: { texto: 'liberado', classe: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-200' },
  retirado: { texto: 'retirado', classe: 'bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200' },
};

export default function PermissoesDaConta({ catalogo, form, onChange, travado = '' }) {
  if (!catalogo) return null;
  const pode = new Set(catalogo.posso_liberar || []);
  const tudo = form.role === 'superadmin';
  const ajustada = (form.liberados || []).length + (form.retirados || []).length > 0;

  return (
    <div className="space-y-3" data-testid="permissoes-da-conta">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-medium">Telas que a pessoa abre</p>
        {ajustada && !travado && (
          <Button type="button" variant="outline" size="sm" data-testid="voltar-ao-modelo"
            onClick={() => onChange({ ...form, liberados: [], retirados: [] })}>
            <RotateCcw className="h-4 w-4 mr-1" /> Voltar ao modelo
          </Button>
        )}
      </div>
      {tudo && <p className="text-xs text-muted-foreground">O superadmin abre todas as telas.</p>}
      {travado && <p className="text-xs text-muted-foreground" data-testid="permissoes-travadas">{travado}</p>}
      {catalogo.areas.map((area) => {
        const daArea = catalogo.codigos.filter((c) => c.area === area.id);
        if (!daArea.length) return null;
        return (
          <fieldset key={area.id} className="rounded-lg border p-3" data-testid={`area-${area.id}`}>
            <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{area.nome}</legend>
            {!tudo && !travado && daArea.every((c) => !pode.has(c.codigo)) && (
              <p className="mb-1 px-2 text-xs text-muted-foreground" data-testid={`area-so-superadmin-${area.id}`}>
                Só o superadmin libera ou retira as telas desta área.
              </p>
            )}
            <div className="grid grid-cols-1 gap-1 sm:grid-cols-2">
              {daArea.map((c) => {
                const de = origem(catalogo, form, c.codigo);
                const bloqueada = tudo || !!travado || !pode.has(c.codigo);
                const selo = SELO[de];
                return (
                  <label key={c.codigo}
                    className={`flex min-h-11 items-center gap-3 rounded px-2 py-1 ${bloqueada ? 'opacity-60' : 'cursor-pointer hover:bg-muted/60'}`}
                    title={!tudo && !travado && !pode.has(c.codigo) ? 'Só o superadmin libera ou retira esta tela' : undefined}>
                    <input type="checkbox" className="h-5 w-5 shrink-0 accent-primary"
                      checked={marcado(catalogo, form, c.codigo)} disabled={bloqueada}
                      onChange={() => onChange(alternar(catalogo, form, c.codigo))}
                      data-testid={`codigo-${c.codigo}`} />
                    <span className="min-w-0 flex-1 text-sm leading-tight">
                      {c.nome}
                      {c.tipo === 'acao' && <span className="block text-xs text-muted-foreground">ação dentro da tela</span>}
                    </span>
                    {selo && !tudo && (
                      <span className={`shrink-0 rounded px-1.5 py-0.5 text-[11px] ${selo.classe}`} data-testid={`origem-${c.codigo}`}>
                        {selo.texto}
                      </span>
                    )}
                  </label>
                );
              })}
            </div>
          </fieldset>
        );
      })}
    </div>
  );
}
