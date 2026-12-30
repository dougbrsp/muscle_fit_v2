'use client';

import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react';
import {
  intensiveBlockLabel,
  intensivePrescribedTarget,
  intensiveRestRecord,
  intensiveShowsPreviousSession,
  intensiveStepLabel,
  intensiveStretchMessage,
  intensiveTapAllowed,
  type IntensiveBlockState,
  type IntensiveProfile,
  type IntensiveSetRecord,
} from '@/lib/workout-mode-intensive';
import type { WeightUnit } from '@/lib/weight-units';
import { buildPreviousSessionRestView, type PreviousSessionRestView } from '@/lib/workout-mode-previous-session';
import type { LastSessionSetsResponse } from '@/lib/workout-mode-types';
import { RPE_TARGET_SCALE } from '@/lib/workout-plan-template-form';
import { DragNumberField } from './DragNumberField';
import { RestTimerHero } from './RestTimer';
import { SteppedField } from './SetLoggerCard';
import type { WorkoutIconAction } from './ui/IconAction';
import styles from './intensive.module.css';

/** Validade de entrada dos campos (não é regra de treino): o estado aceita reps inteiras >= 1 e carga >= 0. */
export const MIN_REPS_INPUT = 1;
export const MIN_LOAD_INPUT = 0;

/**
 * Séries que o servidor ainda não confirmou: gravando (discreto) ou com erro
 * ("Tentar de novo" reenvia a MESMA `client_key`). Nunca some em silêncio.
 */
export function IntensiveSyncNotice({
  records,
  onRetry,
  correctionError = null,
}: {
  records: ReadonlyArray<IntensiveSetRecord>;
  onRetry: (clientKey: string) => void;
  /** Falha ao corrigir (PATCH): fica na tela mesmo quando o campo some com o fim do descanso. */
  correctionError?: string | null;
}) {
  const failed = records.filter((record) => record.sync === 'error');
  const saving = records.filter((record) => record.sync === 'saving');
  if (failed.length === 0 && saving.length === 0 && !correctionError) return null;
  return (
    <>
      {correctionError && (
        <div className={styles.errorBox} role="alert" data-testid="intensive-correction-error">
          <span>{correctionError}</span>
        </div>
      )}
      {failed.map((record) => (
        <div key={record.clientKey} className={styles.errorBox} role="alert" data-testid="intensive-sync-error">
          <span>
            Série {record.index} não foi salva{record.error ? `: ${record.error}` : '.'}
          </span>
          <button type="button" className={styles.editButton} onClick={() => onRetry(record.clientKey)}>
            Tentar de novo
          </button>
        </div>
      ))}
      {saving.length > 0 && (
        <span className={styles.muted} aria-live="polite" data-testid="intensive-sync-saving">
          Salvando série {saving.map((record) => record.index).join(', ')}…
        </span>
      )}
    </>
  );
}

/**
 * Proteção contra toque fantasma na troca automática de tela: um clique cujo
 * `pointerdown` começou antes de `phaseSince` + a janela do módulo
 * (`intensiveTapAllowed`) não chega aos botões da tela nova. Clique de teclado
 * (`detail === 0`, sem ponteiro) sempre passa.
 */
export function useIntensiveTapGuard(state: { phaseSince: number }) {
  const lastDown = useRef<number | null>(null);
  return {
    onPointerDownCapture: () => {
      lastDown.current = Date.now();
    },
    onClickCapture: (event: MouseEvent) => {
      if (event.detail === 0) return;
      if (lastDown.current != null && intensiveTapAllowed(state, lastDown.current)) return;
      event.stopPropagation();
      event.preventDefault();
    },
  };
}

/** Wrapper sem caixa (`display: contents`) com a proteção de toque. */
export function IntensiveTapGuard({ state, children }: { state: { phaseSince: number }; children: ReactNode }) {
  const guard = useIntensiveTapGuard(state);
  return (
    <div className={styles.tapGuard} {...guard}>
      {children}
    </div>
  );
}

/** Foco no título da tela nova (não no botão de ação), uma vez por montagem. */
export function useFocusOnMount<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  useEffect(() => {
    ref.current?.focus({ preventScroll: true });
  }, []);
  return ref;
}

/**
 * Repetições e RPE do registro em números grandes (arrasto vertical, botões,
 * teclado). Passo e escala do RPE: `RPE_TARGET_SCALE` (espelho do backend).
 * Reps: passo de uma repetição (inteiro); sem mínimo/máximo no controle, a
 * validação (inteiro > 0) é do reducer. Sem RPE no registro (snapshot sem
 * RPE-alvo) o campo não tem valor de partida: fica para a revisão. Etapa guiada
 * não tem revisão (`editEmptyRpe`): o campo vazio é preenchido aqui.
 */
export function IntensiveRecordFields({
  record,
  onChange,
  editEmptyRpe = false,
}: {
  record: IntensiveSetRecord;
  onChange: (patch: { reps?: number; rpe?: number }) => void;
  editEmptyRpe?: boolean;
}) {
  // Fixado na montagem: trocar de controle no meio da digitação perderia o foco.
  const [startedEmpty] = useState(record.rpe == null);
  return (
    <div className={styles.recordFields} data-testid="intensive-record-fields">
      {record.reps != null ? (
        <DragNumberField label="Repetições" value={record.reps} step={1} min={MIN_REPS_INPUT} onChange={(reps) => onChange({ reps })} />
      ) : (
        <span className={styles.info} data-testid="intensive-reps-pending">
          Repetições pendentes: confirme na revisão.
        </span>
      )}
      {editEmptyRpe && startedEmpty ? (
        <SteppedField
          label="RPE"
          value={record.rpe}
          onChange={(rpe) => rpe != null && onChange({ rpe })}
          step={RPE_TARGET_SCALE.step}
          min={RPE_TARGET_SCALE.min}
          max={RPE_TARGET_SCALE.max}
          decimalScale={1}
        />
      ) : record.rpe != null ? (
        <DragNumberField
          label="RPE"
          value={record.rpe}
          step={RPE_TARGET_SCALE.step}
          min={RPE_TARGET_SCALE.min}
          max={RPE_TARGET_SCALE.max}
          onChange={(rpe) => onChange({ rpe })}
        />
      ) : (
        <span className={styles.info} data-testid="intensive-rpe-empty">
          RPE: — (registre na revisão)
        </span>
      )}
    </div>
  );
}

/** Alvo PRESCRITO, identificado à parte do registro. */
export function IntensivePrescribedTarget({
  profile,
}: {
  profile: Pick<IntensiveProfile, 'repsTarget' | 'targetRpe' | 'guidedStages'>;
}) {
  const target = intensivePrescribedTarget(profile);
  // Etapa guiada: a faixa da ficha é da série de trabalho (#701). Com RPE-alvo (que o
  // motor pode limitar), ele é o alvo; sem, a etapa vai até a falha.
  if (profile.guidedStages) {
    return (
      <span className={styles.target} data-testid="intensive-prescribed-target">
        {target.rpe != null ? (
          <>
            Alvo da etapa: <strong>RPE {target.rpe.toLocaleString('pt-BR')}</strong>
          </>
        ) : (
          <>
            Alvo: <strong>até a falha</strong>
          </>
        )}
      </span>
    );
  }
  if (target.repsTarget == null && target.rpe == null) return null;
  return (
    <span className={styles.target} data-testid="intensive-prescribed-target">
      Alvo prescrito:
      {target.repsTarget != null && <strong> {target.repsTarget} reps</strong>}
      {target.repsTarget != null && target.rpe != null && ' ·'}
      {target.rpe != null && <strong> RPE {target.rpe.toLocaleString('pt-BR')}</strong>}
    </span>
  );
}

/** Séries de trabalho da sessão anterior, sempre abertas; `current` = posição da próxima série. */
function PreviousSessionSets({ view, current }: { view: PreviousSessionRestView; current: number }) {
  return (
    <section className={styles.previous} aria-labelledby="intensive-previous-title" data-testid="intensive-previous-session">
      <h3 id="intensive-previous-title" className={styles.previousTitle}>
        Treino anterior
        {view.date && ` · ${view.date}`}
        {view.totalReps != null && ` · ${view.totalReps} reps`}
      </h3>
      <ol className={styles.previousList}>
        {view.entries.map((entry) => (
          <li key={entry.position} className={styles.previousSet} aria-current={entry.position === current ? 'true' : undefined}>
            <span className={styles.previousNumber}>{entry.position}ª</span> {entry.text}
          </li>
        ))}
      </ol>
    </section>
  );
}

type Props = {
  state: IntensiveBlockState;
  profile: IntensiveProfile;
  /** `planExercise.muscle_primary` (rótulo legível) para a mensagem de alongamento. */
  musclePrimary: string | null;
  weightUnit: WeightUnit;
  /** Resposta de `last-session-sets`, só quando a consulta deu certo. */
  previousSession?: LastSessionSetsResponse | null;
  /** Ajuste da carga das próximas séries (não mexe no cronômetro). */
  adjustSlot?: ReactNode;
  iconActions?: WorkoutIconAction[];
  onRestAdjusted: (endsAt: number, totalSeconds: number) => void;
  /** Contador zerado: o bloco avança sozinho para a próxima série. */
  onRestExpired: (now: number, restKey: string) => void;
  /** "Pular descanso". */
  onSkipRest: (now: number) => void;
  onUpdateRecord: (clientKey: string, patch: { reps?: number; rpe?: number }) => void;
  onRetry: (clientKey: string) => void;
  correctionError?: string | null;
};

/**
 * Descanso do bloco: o `RestTimerHero` de sempre (fim absoluto, ±15 s,
 * bipe/vibração, recálculo ao voltar do segundo plano) com o intervalo da
 * prescrição; zerar avança sozinho (`REST_EXPIRED`). No meio: a mensagem de
 * alongamento (só quando o seletor devolve texto, FST-7), Repetições e RPE do
 * registro da série que acabou e o alvo prescrito à parte. Editar não toca no
 * relógio (o hero vive no próprio estado, chaveado por `rest.key`).
 */
export function IntensiveRest({
  state,
  profile,
  musclePrimary,
  weightUnit,
  previousSession = null,
  adjustSlot = null,
  iconActions = [],
  onRestAdjusted,
  onRestExpired,
  onSkipRest,
  onUpdateRecord,
  onRetry,
  correctionError = null,
}: Props) {
  const titleRef = useFocusOnMount<HTMLHeadingElement>();
  const rest = state.rest;
  const record = intensiveRestRecord(state);
  if (!rest) return null;
  const stretch = intensiveStretchMessage(profile, musclePrimary);
  const restKey = rest.key;
  const previous = intensiveShowsPreviousSession(profile) ? buildPreviousSessionRestView(previousSession, weightUnit) : null;
  return (
    <IntensiveTapGuard state={state}>
      <IntensiveSyncNotice records={state.records} onRetry={onRetry} correctionError={correctionError} />
      <RestTimerHero
        restKey={restKey}
        initialSeconds={rest.totalSeconds}
        getStored={() => ({ rest_key: restKey, rest_ends_at: rest.endsAt, total_seconds: rest.totalSeconds })}
        onEndsAtChange={onRestAdjusted}
        onExpired={() => onRestExpired(Date.now(), restKey)}
        onFinish={(skipped) => (skipped ? onSkipRest(Date.now()) : onRestExpired(Date.now(), restKey))}
        isExerciseTransition={false}
        hasNextExercise
        nextSet={{ label: intensiveBlockLabel(state), weightKg: state.planned.kg }}
        weightUnit={weightUnit}
        iconActions={iconActions}
      >
        <section className={styles.card} aria-labelledby="intensive-rest-title" data-testid="intensive-rest-panel">
          <h2 id="intensive-rest-title" ref={titleRef} tabIndex={-1} className={styles.screenTitle}>
            {record ? `${intensiveStepLabel(state.techniqueCode, record.index, state.totalSets)} registrada` : 'Descanso'}
          </h2>
          {stretch && (
            <span className={styles.stretch} data-testid="intensive-stretch">
              {stretch}
            </span>
          )}
          {record && <IntensiveRecordFields record={record} onChange={(patch) => onUpdateRecord(record.clientKey, patch)} />}
          <IntensivePrescribedTarget profile={profile} />
          {previous && <PreviousSessionSets view={previous} current={state.currentSet} />}
          {adjustSlot}
        </section>
      </RestTimerHero>
    </IntensiveTapGuard>
  );
}
