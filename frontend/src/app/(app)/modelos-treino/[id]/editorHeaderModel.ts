// Estado do editor desktop (#494) para o ponto colorido do cabeçalho. Só UI: nenhuma regra de motor.

export type EditorStatus = 'readonly' | 'unsaved' | 'draft' | 'saved';

export type EditorStatusInput = {
  /** Leitor confirmado (usuário e Modelo carregados, sem permissão de escrita). */
  readOnly: boolean;
  /** Modelo novo (inclui o rascunho da periodização): ainda não existe no servidor. */
  isNew: boolean;
  /** Estado em tela difere do último carregado ou salvo. */
  dirty: boolean;
  /** Há rascunho salvo no servidor (067) ainda não publicado. */
  hasServerDraft: boolean;
};

export const EDITOR_STATUS_LABEL: Record<EditorStatus, string> = {
  readonly: 'Somente leitura',
  unsaved: 'Alterações não salvas',
  draft: 'Rascunho não publicado',
  saved: 'Salvo',
};

export const EDITOR_STATUS_COLOR: Record<EditorStatus, string> = {
  readonly: 'blue',
  unsaved: 'orange',
  draft: 'yellow',
  saved: 'green',
};

/** Prioridade: somente leitura > não salvo (novo ou alterado) > rascunho no servidor > salvo. */
export function editorStatus({ readOnly, isNew, dirty, hasServerDraft }: EditorStatusInput): EditorStatus {
  if (readOnly) return 'readonly';
  if (isNew || dirty) return 'unsaved';
  if (hasServerDraft) return 'draft';
  return 'saved';
}

/** O endpoint de duplicar copia o que está salvo: sem cópia de modelo novo nem de alterações em tela. */
export function duplicateBlockedReason({ isNew, dirty }: { isNew: boolean; dirty: boolean }): string | null {
  return isNew || dirty ? 'Salve antes de duplicar.' : null;
}

/** Foto comparada para `dirty`: sem `generation_log_id`, que só vai no primeiro POST e não é alteração do usuário. */
export function editorSnapshotOf(payload: object): string {
  return JSON.stringify({ ...payload, generation_log_id: undefined });
}
