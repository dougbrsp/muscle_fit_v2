'use client';

import { IconArrowsExchange, IconPlayerSkipForward, IconPlayerStop, IconTarget } from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { FORM_PRACTICE_LABEL, showFormPracticeAction } from '@/lib/form-practice';
import type { WeightUnit } from '@/lib/weight-units';
import type { LastSessionSetsResponse } from '@/lib/workout-mode-types';
import {
  type IntensiveBlockState,
  type IntensiveEvent,
  type IntensiveProfile,
  type IntensiveSetRecord,
} from '@/lib/workout-mode-intensive';
import { IntensiveBriefing } from './IntensiveBriefing';
import { IntensiveRest, IntensiveSyncNotice } from './IntensiveRest';
import { IntensiveReview, type IntensiveSetCorrection } from './IntensiveReview';
import { IntensiveSetEntry } from './IntensiveSetEntry';
import { QuickLoadAdjustment } from './QuickLoadAdjustment';
import type { WorkoutIconAction } from './ui/IconAction';
import styles from './intensive.module.css';

export type IntensiveBlockProps = {
  state: IntensiveBlockState;
  profile: IntensiveProfile;
  exerciseName: string;
  equipmentName: string | null;
  repsTarget: string | null;
  /** `planExercise.muscle_primary` (rótulo legível): "Alongue o músculo …" no descanso do FST-7. */
  musclePrimary: string | null;
  /** `set_number` físico da próxima série: `nextIntensiveSetNumber(state, serverSets)`. */
  nextSetNumber: number;
  weightUnit: WeightUnit;
  /** Sessão anterior do exercício, mostrada no descanso (só GVT). */
  previousSession?: LastSessionSetsResponse | null;
  loadIncrementKg: number | null | undefined;
  loadSuffix?: string | null;
  /** Linha "Próximo exercício" antes do rodapé da série. */
  nextExerciseLine?: ReactNode;
  /** Toda mudança (série registrada, edição, fim do descanso) passa por aqui; a tela dona envia o que `intensiveOutbox` apontar. */
  dispatch: (event: IntensiveEvent) => void;
  onRetry: (clientKey: string) => void;
  onCorrect: (record: IntensiveSetRecord, correction: IntensiveSetCorrection) => Promise<void>;
  onFinish: () => void;
  /** Trocar exercício/equipamento (fluxo de sempre); ausente = sem a ação. */
  onSwap?: () => void;
  onSkipExercise: () => void;
  /** Falha do último PATCH de reps; vive no bloco, não no stepper (que some com o descanso). */
  correctionError?: string | null;
  /** #213: marca atual e ação de alternar; `formPracticeLocked` vem do servidor. Ausente = sem ação. */
  formPractice?: boolean;
  onToggleFormPractice?: () => void;
  formPracticeLocked?: boolean;
};

/**
 * Orquestra o bloco do Modo Intensivo pela fase da máquina de estados
 * (`workout-mode-intensive.ts`): briefing, série ("Iniciar descanso"),
 * descanso (registro editável, avança sozinho ao zerar) e revisão. Não grava
 * nada: a tela dona (`PlanExecutionScreen`) envia o que `intensiveOutbox`
 * apontar (POST/PATCH) e despacha `SAVE_OK`/`EDIT_SENT`/`SAVE_FAILED`.
 */
export function IntensiveBlock({
  state,
  profile,
  exerciseName,
  equipmentName,
  repsTarget,
  musclePrimary,
  nextSetNumber,
  weightUnit,
  previousSession = null,
  loadIncrementKg,
  loadSuffix = null,
  nextExerciseLine = null,
  dispatch,
  onRetry,
  onCorrect,
  onFinish,
  onSwap,
  onSkipExercise,
  correctionError = null,
  formPractice = false,
  onToggleFormPractice,
  formPracticeLocked = false,
}: IntensiveBlockProps) {
  const swapAction: WorkoutIconAction[] = onSwap
    ? [
        {
          key: 'swap',
          label: 'Trocar exercício',
          caption: 'Trocar',
          icon: <IconArrowsExchange size={20} />,
          onClick: onSwap,
          testId: 'intensive-swap',
        },
      ]
    : [];
  // #213: marca/desmarca o aprimoramento de técnica até a 1ª série de trabalho (travado pelo servidor).
  if (onToggleFormPractice && showFormPracticeAction(formPractice, formPracticeLocked)) {
    swapAction.push({
      key: 'form-practice',
      label: FORM_PRACTICE_LABEL,
      caption: 'Técnica',
      icon: <IconTarget size={20} />,
      onClick: onToggleFormPractice,
      disabled: formPracticeLocked,
      active: formPractice,
      testId: 'execution-form-practice-toggle',
    });
  }
  const skipAction: WorkoutIconAction = {
    key: 'skip',
    label: 'Pular exercício',
    caption: 'Pular',
    icon: <IconPlayerSkipForward size={20} />,
    onClick: onSkipExercise,
    testId: 'intensive-skip-exercise',
  };
  const endAction: WorkoutIconAction = {
    key: 'end',
    label: 'Encerrar técnica',
    caption: 'Encerrar',
    icon: <IconPlayerStop size={20} />,
    onClick: () => dispatch({ type: 'END_TECHNIQUE', now: Date.now() }),
    testId: 'intensive-end-technique',
  };

  const adjust = profile.allowsFatigueDrop ? (
    <QuickLoadAdjustment
      plannedKg={state.planned.kg}
      weightUnit={weightUnit}
      loadIncrementKg={loadIncrementKg}
      loadSuffix={loadSuffix}
      canUndo={state.undo.length > 0}
      onAdjust={(kg, source) => dispatch({ type: 'ADJUST_LOAD', kg, source })}
      onUndo={() => dispatch({ type: 'UNDO_ADJUST' })}
    />
  ) : null;

  switch (state.phase) {
    case 'BRIEFING':
      return (
        <IntensiveBriefing
          profile={profile}
          exerciseName={exerciseName}
          equipmentName={equipmentName}
          plannedKg={state.planned.kg}
          weightUnit={weightUnit}
          loadSuffix={loadSuffix}
          repsTarget={repsTarget}
          iconActions={[...swapAction, skipAction]}
          adjustSlot={adjust}
          onEquipmentClick={onSwap}
          onStart={() => dispatch({ type: 'START', now: Date.now() })}
        />
      );
    case 'SERIE_EM_EXECUCAO':
      return (
        <>
          <IntensiveSyncNotice records={state.records} onRetry={onRetry} correctionError={correctionError} />
          <IntensiveSetEntry
            // Série nova = tela nova (chave de idempotência e foco novos).
            key={state.currentSet}
            state={state}
            profile={profile}
            nextSetNumber={nextSetNumber}
            weightUnit={weightUnit}
            loadIncrementKg={loadIncrementKg}
            loadSuffix={loadSuffix}
            dispatch={dispatch}
            beforeActions={nextExerciseLine}
            iconActions={[...swapAction, skipAction, endAction]}
            equipmentName={equipmentName}
            onEquipmentClick={onSwap}
          />
        </>
      );
    case 'DESCANSO':
      return (
        <IntensiveRest
          key={state.rest?.key}
          state={state}
          profile={profile}
          musclePrimary={musclePrimary}
          weightUnit={weightUnit}
          previousSession={previousSession}
          adjustSlot={adjust}
          iconActions={[...swapAction, endAction]}
          onRestAdjusted={(endsAt, totalSeconds) => dispatch({ type: 'REST_ADJUSTED', endsAt, totalSeconds })}
          onRestExpired={(now, restKey) => dispatch({ type: 'REST_EXPIRED', now, restKey })}
          onSkipRest={(now) => dispatch({ type: 'SKIP_REST', now })}
          onUpdateRecord={(clientKey, patch) => dispatch({ type: 'UPDATE_RECORD', clientKey, ...patch })}
          onRetry={onRetry}
          correctionError={correctionError}
        />
      );
    case 'REGISTRO_PENDENTE':
      return (
        <section className={styles.card} aria-label="Gravando o bloco" data-testid="intensive-registering">
          <span className={styles.headline}>{profile.techniqueName}</span>
          <span className={styles.info}>Confirmando as séries com o servidor antes da revisão…</span>
          <IntensiveSyncNotice records={state.records} onRetry={onRetry} />
        </section>
      );
    case 'REVISAO_FINAL':
      return (
        <IntensiveReview
          state={state}
          profile={profile}
          weightUnit={weightUnit}
          loadSuffix={loadSuffix}
          onCorrect={onCorrect}
          onRetry={onRetry}
          onFinish={onFinish}
        />
      );
    case 'TECNICA_CONCLUIDA':
      // A tela dona segue quando a atividade atualizar; até lá (ex.: offline), nada de tela em branco.
      return (
        <section className={styles.card} role="status" data-testid="intensive-technique-done">
          <span className={styles.headline}>{profile.techniqueName}</span>
          <span className={styles.info}>Técnica concluída. Seguindo para o próximo passo…</span>
          <IntensiveSyncNotice records={state.records} onRetry={onRetry} />
        </section>
      );
    default:
      return null;
  }
}
