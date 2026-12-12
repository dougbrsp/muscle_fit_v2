// Lógica pura do painel "Editar exercício" (#460, #494): pendência, patch e desfazer da aplicação automática.
// Só compara e monta patch; nenhuma regra de técnica, segurança, faixa ou equipamento (donos: cards e motores).
import type { ItemState } from '@/lib/workout-plan-template-form';

/** Aviso de somente leitura do painel e da Edição avançada (mesmo texto nas duas vistas). */
export const READ_ONLY_ITEM_NOTICE = 'Somente leitura: não é possível editar este exercício.';

/** Campos que não são edição do usuário. */
const IGNORED_KEYS: ReadonlyArray<keyof ItemState> = ['localId'];

const RPE_GROUP: ReadonlyArray<keyof ItemState> = ['rpe_targets_by_set', 'rpe_target', 'rpe_edited'];

// Igualdade estrutural dos valores do item (números, textos, listas de RPE e alternativas).
function sameValue(a: unknown, b: unknown): boolean {
  return JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
}

/** Patch com só os campos da cópia que diferem do item original (listas inteiras: RPE por série, alternativas). */
export function buildItemPatch(original: ItemState, draft: ItemState): Partial<ItemState> {
  const patch: Record<string, unknown> = {};
  const keys = new Set([...Object.keys(original), ...Object.keys(draft)]) as Set<keyof ItemState>;
  for (const key of keys) {
    if (IGNORED_KEYS.includes(key)) continue;
    if (!sameValue(original[key], draft[key])) patch[key] = draft[key] === undefined ? null : draft[key];
  }
  return patch as Partial<ItemState>;
}

export function hasPendingChanges(original: ItemState | null, draft: ItemState | null): boolean {
  if (!original || !draft) return false;
  return Object.keys(buildItemPatch(original, draft)).length > 0;
}

/**
 * Desfazer de uma aplicação automática (#494): devolve cada campo do `patch` ao valor de `before`
 * (campo ausente antes volta a `null`). Com `current` (o item como está agora no rascunho em tela),
 * só desfaz os campos que ainda têm o valor aplicado: edição posterior do mesmo campo prevalece.
 * Item removido depois da aplicação: quem chama não acha o item e não faz nada.
 */
export function buildUndoPatch(
  before: ItemState,
  patch: Partial<ItemState>,
  current?: ItemState | null,
): Partial<ItemState> {
  const undo: Record<string, unknown> = {};
  // A trinca de RPE é desfeita inteira ou não é: se algum campo dela foi reeditado, nenhum é revertido.
  const rpeDiverged =
    !!current && RPE_GROUP.some((k) => k in patch && !sameValue(current[k], patch[k]));
  for (const key of Object.keys(patch) as Array<keyof ItemState>) {
    if (IGNORED_KEYS.includes(key)) continue;
    if (rpeDiverged && RPE_GROUP.includes(key)) continue;
    if (current && !sameValue(current[key], patch[key])) continue;
    undo[key] = before[key] === undefined ? null : before[key];
  }
  return undo as Partial<ItemState>;
}

/** Desfazer: o item de `slotLocalId`/`itemLocalId` nos slots atuais, ou null se foi removido ou recarregado. */
export function findUndoTarget(
  slots: ReadonlyArray<{ localId: string; items: ReadonlyArray<ItemState> }>,
  slotLocalId: string,
  itemLocalId: string,
): ItemState | null {
  return slots.find((s) => s.localId === slotLocalId)?.items.find((it) => it.localId === itemLocalId) ?? null;
}
