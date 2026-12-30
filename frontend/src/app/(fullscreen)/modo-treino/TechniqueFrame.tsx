'use client';

import { createPortal } from 'react-dom';
import { getAdvancedTechniqueApplicationNoun } from '@/lib/advanced-techniques';
import type { IntensiveProfile, IntensiveStagesState } from '@/lib/workout-mode-intensive';
import styles from './intensive.module.css';

/** "Rest-pause · mini-bloco 1 de 2" / "Parciais · pausa · série 2 de 2". */
export function techniqueFrameLabel(
  state: Pick<IntensiveStagesState, 'techniqueCode' | 'phase' | 'currentStage' | 'totalStages'>,
  profile: Pick<IntensiveProfile, 'techniqueName'>,
): string {
  const noun = getAdvancedTechniqueApplicationNoun(state.techniqueCode).split(' ')[0].toLowerCase();
  const pausing = (state.phase === 'PAUSA_INICIAL' || state.phase === 'TRANSICAO') && state.currentStage <= state.totalStages;
  const stage = `${noun} ${Math.min(state.currentStage, state.totalStages)} de ${state.totalStages}`;
  return [profile.techniqueName, pausing ? 'pausa' : null, stage].filter(Boolean).join(' · ');
}

/**
 * Sinalização contínua da técnica guiada (#701): borda laranja fixa nas bordas
 * da tela (não intercepta toque) e o rótulo na vaga fixa do topo (sem ela, no
 * próprio fluxo). A borda fica FORA do cabeçalho: o `backdrop-filter` dele
 * prenderia o `position: fixed`.
 */
export function TechniqueFrame({ label, headerSlot }: { label: string; headerSlot?: HTMLElement | null }) {
  const tag = (
    <div className={styles.techniqueLabel} data-testid="technique-label">
      {label}
    </div>
  );
  return (
    <>
      <div className={styles.techniqueFrame} aria-hidden="true" data-testid="technique-frame" />
      {headerSlot ? createPortal(tag, headerSlot) : tag}
    </>
  );
}
