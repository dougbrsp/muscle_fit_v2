'use client';

import { IconCheck, IconPlayerPlay, IconPlus } from '@tabler/icons-react';
import { useEffect, useRef, useState } from 'react';
import {
  intensiveRestSeconds,
  intensiveStagePauseRemainingSeconds,
  intensiveStagesCanAdd,
  intensiveStagesInitialPause,
  intensiveStagesLabel,
  intensiveStagesReady,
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

/** Desta abertura da tela: quando abriu e as pausas já avisadas (o componente remonta a cada transição). */
export type PauseSignal = { openedAt: number; done: Set<string> };

/**
 * Transição entre etapas (rest-pause / drop set): Repetições e RPE da etapa
 * que acabou, editáveis (`UPDATE_RECORD`). Com pausa (`state.pause`): contagem
 * regressiva que, ao zerar, despacha `PAUSE_EXPIRED` e a próxima etapa aparece
 * sozinha; "Pular pausa" = `CONFIRM_STAGE`. Sem pausa (ou última etapa): o
 * botão confirma o registro e segue (`CONFIRM_STAGE`). Sem texto de alongamento.
 * PAUSA_INICIAL (antes da etapa 1): a mesma contagem, sem registro editável.
 * Etapa guiada (#701): ao zerar, avisa uma vez e ESPERA o toque ("Iniciar …");
 * no fim do rest-pause, "Concluir" ou "Mais um mini-bloco".
 */
export function IntensiveStageRest({
  state,
  profile,
  dispatch,
  iconActions = [],
  pauseSignal,
}: {
  state: IntensiveStagesState;
  profile: IntensiveProfile;
  dispatch: (event: IntensiveStagesEvent) => void;
  iconActions?: WorkoutIconAction[];
  pauseSignal?: PauseSignal;
}) {
  const titleRef = useFocusOnMount<HTMLHeadingElement>();
  const record = intensiveStageTransitionRecord(state);
  const pause = state.pause;
  const now = useNow(pause != null);
  const remaining = intensiveStagePauseRemainingSeconds(state, now);
  const pauseKey = pause?.key;
  const expired = pause != null && remaining <= 0;
  const guided = profile.guidedStages;
  const ready = intensiveStagesReady(state, now);
  const canAdd = intensiveStagesCanAdd(state);
  const initialPause = intensiveStagesInitialPause(state) != null;

  // Guiada: avisa a pausa vista correndo, ou a inicial desta abertura que já nasceu
  // vencida (a série demorou a salvar). Reaberta já vencida, não; a do mini-bloco extra
  // também não (conta da etapa anterior e aparece no próprio toque). A chave leva `endsAt`:
  // o mini-bloco extra cria outra pausa sem remontar a tela.
  const local = useRef<PauseSignal>({ openedAt: Infinity, done: new Set() });
  const armed = useRef<string | null>(null);
  useEffect(() => {
    if (!guided || !pause) return;
    const { openedAt, done } = pauseSignal ?? local.current;
    const id = `${pause.key}:${pause.endsAt}`;
    if (pause.endsAt > Date.now()) armed.current = id;
    else if (!done.has(id) && (armed.current === id || (initialPause && pause.startedAt >= openedAt))) {
      done.add(id);
      signalTimerFinished();
    }
  }, [guided, pause, now, pauseSignal, initialPause]);

  useEffect(() => {
    if (guided || !expired || !pauseKey) return;
    signalTimerFinished();
    dispatch({ type: 'PAUSE_EXPIRED', now: Date.now(), restKey: pauseKey });
  }, [guided, expired, pauseKey, dispatch]);

  const done = record ? intensiveStepLabel(state.techniqueCode, record.index, state.totalStages) : null;
  const isLast = state.currentStage > state.totalStages;
  const startLabel = pause && !ready ? 'Iniciar agora' : `Iniciar ${intensiveStagesLabel(state).toLowerCase()}`;
  const confirmLabel = guided
    ? isLast ? 'Concluir' : startLabel
    : isLast ? 'Confirmar e concluir' : pause ? 'Pular pausa' : `Confirmar e seguir`;
  // "Série (parcial)" e "Repetição extra" são femininos; "Mini-bloco" e "Drop", não.
  const title = done ? `${done} ${/^(Série|Repetição)/.test(done) ? 'registrada' : 'registrado'}` : initialPause ? 'Pausa antes da etapa' : 'Registro da etapa';

  return (
    <IntensiveTapGuard state={state}>
      <section className={`${styles.card} ${styles.screen}`} aria-labelledby="intensive-stage-rest-title" data-testid="intensive-stage-rest">
        {/* Guiada: o nome da técnica já está no rótulo fixo do topo. */}
        {!guided && <span className={styles.headline}>{profile.techniqueName}</span>}
        <h2 id="intensive-stage-rest-title" ref={titleRef} tabIndex={-1} className={styles.screenTitle}>
          {title}
        </h2>
        {pause && (
          <div
            className={[styles.pauseClock, guided && styles.pauseGuided, ready && styles.pauseReady].filter(Boolean).join(' ')}
            data-testid="intensive-pause"
          >
            <span className={styles.tileLabel}>{ready ? 'Pausa concluída' : 'Pausa'}</span>
            {/* role="timer" sem aria-live: o leitor não anuncia cada segundo. */}
            <span className={styles.pauseValue} role="timer" aria-label={ready ? 'Pausa concluída' : `Pausa: ${remaining} segundos restantes`} data-testid="intensive-pause-remaining">
              {ready ? 'Pronto' : clock(remaining)}
            </span>
            {!isLast && <span className={styles.info}>Próximo: {intensiveStagesLabel(state)}</span>}
          </div>
        )}
        <span className={styles.srOnly} aria-live="polite">
          {expired ? 'Pausa concluída' : ''}
        </span>
        {record && (
          <IntensiveRecordFields
            record={record}
            editEmptyRpe={guided}
            onChange={(patch) => dispatch({ type: 'UPDATE_RECORD', clientKey: record.clientKey, ...patch })}
          />
        )}
        <IntensivePrescribedTarget profile={profile} />
      </section>
      <WorkoutActionBar
        primaryLabel={confirmLabel}
        primaryIcon={guided && !isLast ? <IconPlayerPlay size={20} /> : <IconCheck size={20} />}
        onPrimary={() => dispatch({ type: 'CONFIRM_STAGE', now: Date.now() })}
        primaryTestId="intensive-stage-confirm"
        iconActions={iconActions}
        secondary={
          canAdd
            ? [
                {
                  key: 'add-stage',
                  label: 'Mais um mini-bloco',
                  icon: <IconPlus size={16} />,
                  onClick: () => dispatch({ type: 'ADD_STAGE', now: Date.now(), pauseSeconds: intensiveRestSeconds(profile) }),
                  testId: 'intensive-stage-add',
                },
              ]
            : []
        }
      />
    </IntensiveTapGuard>
  );
}
