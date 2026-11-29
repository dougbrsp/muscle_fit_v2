'use client';

import { IconCheck } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import {
  intensiveStagePauseRemainingSeconds,
  intensiveStagesInitialPause,
  intensiveStagesLabel,
  intensiveStageTransitionRecord,
  intensiveStepLabel,
  type IntensiveProfile,
  type IntensiveStagesEvent,
  type IntensiveStagesState,
} from '@/lib/workout-mode-intensive';
import { IntensivePrescribedTarget, IntensiveRecordFields, IntensiveTapGuard, useFocusOnMount } from './IntensiveRest';
import { signalTimerFinished } from './timer-feedback';
import type { WorkoutIconAction } from './ui/IconAction';
import { WorkoutActionBar } from './ui/WorkoutActionBar';
import styles from './intensive.module.css';

/** Relógio de parede só enquanto a pausa corre (o tempo vem de `endsAt`, nunca de um contador). */
function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return undefined;
    const tick = () => setNow(Date.now());
    tick();
    const id = window.setInterval(tick, 250);
    // Volta de segundo plano / tela bloqueada: recalcula na hora.
    document.addEventListener('visibilitychange', tick);
    return () => {
      window.clearInterval(id);
      document.removeEventListener('visibilitychange', tick);
    };
  }, [active]);
  return now;
}

function clock(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

/**
 * Transição entre etapas (rest-pause / drop set): Repetições e RPE da etapa
 * que acabou, editáveis (`UPDATE_RECORD`). Com pausa (`state.pause`): contagem
 * regressiva que, ao zerar, despacha `PAUSE_EXPIRED` e a próxima etapa aparece
 * sozinha; "Pular pausa" = `CONFIRM_STAGE`. Sem pausa (ou última etapa): o
 * botão confirma o registro e segue (`CONFIRM_STAGE`). Sem texto de alongamento.
 * PAUSA_INICIAL (antes da etapa 1): a mesma contagem, sem registro editável.
 */
export function IntensiveStageRest({
  state,
  profile,
  dispatch,
  iconActions = [],
}: {
  state: IntensiveStagesState;
  profile: IntensiveProfile;
  dispatch: (event: IntensiveStagesEvent) => void;
  iconActions?: WorkoutIconAction[];
}) {
  const titleRef = useFocusOnMount<HTMLHeadingElement>();
  const record = intensiveStageTransitionRecord(state);
  const pause = state.pause;
  const now = useNow(pause != null);
  const remaining = intensiveStagePauseRemainingSeconds(state, now);
  const pauseKey = pause?.key;
  const expired = pause != null && remaining <= 0;

  useEffect(() => {
    if (!expired || !pauseKey) return;
    signalTimerFinished();
    dispatch({ type: 'PAUSE_EXPIRED', now: Date.now(), restKey: pauseKey });
  }, [expired, pauseKey, dispatch]);

  const done = record ? intensiveStepLabel(state.techniqueCode, record.index, state.totalStages) : null;
  const initialPause = intensiveStagesInitialPause(state) != null;
  const isLast = state.currentStage > state.totalStages;
  const confirmLabel = isLast ? 'Confirmar e concluir' : pause ? 'Pular pausa' : `Confirmar e seguir`;
  const title = done ? `${done} registrado` : initialPause ? 'Pausa antes da etapa' : 'Registro da etapa';

  return (
    <IntensiveTapGuard state={state}>
      <section className={`${styles.card} ${styles.screen}`} aria-labelledby="intensive-stage-rest-title" data-testid="intensive-stage-rest">
        <span className={styles.headline}>{profile.techniqueName}</span>
        <h2 id="intensive-stage-rest-title" ref={titleRef} tabIndex={-1} className={styles.screenTitle}>
          {title}
        </h2>
        {pause && (
          <div className={styles.pauseClock} data-testid="intensive-pause">
            <span className={styles.tileLabel}>Pausa</span>
            {/* role="timer" sem aria-live: o leitor não anuncia cada segundo. */}
            <span className={styles.pauseValue} role="timer" aria-label={`Pausa: ${remaining} segundos restantes`} data-testid="intensive-pause-remaining">
              {clock(remaining)}
            </span>
            {!isLast && <span className={styles.info}>Próximo: {intensiveStagesLabel(state)}</span>}
          </div>
        )}
        <span className={styles.srOnly} aria-live="polite">
          {expired ? 'Pausa concluída' : ''}
        </span>
        {record && <IntensiveRecordFields record={record} onChange={(patch) => dispatch({ type: 'UPDATE_RECORD', clientKey: record.clientKey, ...patch })} />}
        <IntensivePrescribedTarget profile={profile} />
      </section>
      <WorkoutActionBar
        primaryLabel={confirmLabel}
        primaryIcon={<IconCheck size={20} />}
        onPrimary={() => dispatch({ type: 'CONFIRM_STAGE', now: Date.now() })}
        primaryTestId="intensive-stage-confirm"
        iconActions={iconActions}
      />
    </IntensiveTapGuard>
  );
}
