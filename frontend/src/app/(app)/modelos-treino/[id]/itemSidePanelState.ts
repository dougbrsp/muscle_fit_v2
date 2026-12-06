// Lógica pura do painel "Editar exercício" (#460): pendência, patch e decisão de troca de seleção.
// Só compara e monta patch; nenhuma regra de técnica, segurança, faixa ou equipamento (donos: cards e motores).
import type { ItemState } from '@/lib/workout-plan-template-form';

/** Campos que não são edição do usuário. */
const IGNORED_KEYS: ReadonlyArray<keyof ItemState> = ['localId'];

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

/** Aplicar só com pendência e fora de leitura. */
export function canApply(original: ItemState | null, draft: ItemState | null, readOnly: boolean): boolean {
  return !readOnly && hasPendingChanges(original, draft);
}

export type LeaveChoice = 'apply' | 'discard' | 'back';

export type LeaveDecision = {
  /** Grava o patch no rascunho do builder antes de sair. */
  apply: boolean;
  /** Prossegue com a troca/fechamento pedido. */
  proceed: boolean;
};

/** Sem pendência a troca segue direto (null); com pendência exige escolha. */
export function leaveNeedsConfirm(pending: boolean): boolean {
  return pending;
}

/** Aplicar grava e segue; Descartar segue sem gravar; Voltar mantém a seleção e a cópia. */
export function resolveLeave(choice: LeaveChoice): LeaveDecision {
  if (choice === 'apply') return { apply: true, proceed: true };
  if (choice === 'discard') return { apply: false, proceed: true };
  return { apply: false, proceed: false };
}
