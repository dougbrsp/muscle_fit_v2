'use client';

import { IconCheck, IconPlayerPlay, IconPlus } from '@tabler/icons-react';
import { useEffect, useId, useRef, useState, type ComponentProps } from 'react';
import { DISPLAY_DECIMALS, fromKg, loadStepperStep, toKg, type WeightUnit } from '@/lib/weight-units';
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
  type IntensiveSetRecord,
  type IntensiveStagesEvent,
  type IntensiveStagesState,
} from '@/lib/workout-mode-intensive';
import { RPE_TARGET_SCALE } from '@/lib/workout-plan-template-form';
import {
  IntensivePrescribedTarget,
  IntensiveRecordFields,
  IntensiveTapGuard,
  MIN_REPS_INPUT,
  useFocusOnMount,
} from './IntensiveRest';
import { SteppedField } from './SetLoggerCard';
import { signalTimerFinished } from './timer-feedback';
import type { WorkoutIconAction } from './ui/IconAction';
import { WorkoutActionBar } from './ui/WorkoutActionBar';
import styles from './intensive.module.css';
import cardStyles from './workout-mode.module.css';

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

type LoadProps = {
  weightUnit: WeightUnit;
  loadIncrementKg: number | null | undefined;
  loadSuffix?: string | null;
};

type RecordPatch = { reps?: number; rpe?: number; weightKg?: number };

/**
 * `SteppedField` cujo digitado só vale ao sair do campo, no Enter ou no toque em outro
 * ponto da tela (um envio, nunca um por tecla); − e + valem na hora. Vazio, inválido ou
 * igual ao gravado: nada é enviado e fica o anterior.
 */
function CommitField({
  value,
  valid,
  onCommit,
  className,
  testId,
  ...field
}: Omit<ComponentProps<typeof SteppedField>, 'onChange'> & {
  valid: (typed: number) => boolean;
  onCommit: (typed: number) => void;
  className?: string;
  testId?: string;
}) {
  const [draft, setDraft] = useState<number | null | undefined>(undefined);
  // Espelho síncrono: o clique de − / + confirma antes do próximo render.
  const pending = useRef<number | null | undefined>(undefined);
  const box = useRef<HTMLDivElement>(null);
  // No blur o Mantine recorta para a escala e chama `onChange` antes do `onBlur` daqui:
  // o recortado é ignorado, e fora da escala fica o anterior (como no toque fora).
  const blurring = useRef(false);

  function commit() {
    const typed = pending.current;
    if (typed === undefined) return;
    pending.current = undefined;
    setDraft(undefined);
    if (typed != null && Number.isFinite(typed) && typed !== value && valid(typed)) onCommit(typed);
  }
  const latest = useRef(commit);
  latest.current = commit;

  // O toque num botão não tira o foco no Safari do iPhone: com rascunho, qualquer toque
  // fora do próprio input confirma antes do clique.
  const drafting = draft !== undefined;
  useEffect(() => {
    if (!drafting) return undefined;
    const onPointerDown = (event: Event) => {
      if (event.target !== box.current?.querySelector('input')) latest.current();
    };
    document.addEventListener('pointerdown', onPointerDown, true);
    return () => document.removeEventListener('pointerdown', onPointerDown, true);
  }, [drafting]);

  return (
    <div
      ref={box}
      className={className}
      style={className ? undefined : { display: 'contents' }}
      data-testid={testId}
      onBlurCapture={() => {
        blurring.current = true;
      }}
      onBlur={() => {
        blurring.current = false;
        commit();
      }}
      onKeyDown={(event) => {
        if (event.key === 'Enter') commit();
      }}
      // − e +: o foco pode seguir no input, então confirma no próprio clique.
      onClick={(event) => {
        if ((event.target as Element).closest('button')) commit();
      }}
    >
      <SteppedField
        {...field}
        value={draft === undefined ? value : draft}
        onChange={(typed) => {
          if (blurring.current) return;
          pending.current = typed;
          setDraft(typed);
        }}
      />
    </div>
  );
}

/**
 * Carga da etapa guiada (#753): o campo das séries comuns, que aceita digitar, com a regra
 * de `CommitField`. Sem digitação nada é convertido de volta (lb não desloca o kg).
 */
export function GuidedLoadField({
  kg,
  weightUnit,
  loadIncrementKg,
  loadSuffix,
  onCommit,
}: LoadProps & { kg: number | null; onCommit: (kg: number) => void }) {
  return (
    <CommitField
      className={cardStyles.fieldGrid}
      testId="intensive-planned-load"
      label="Carga"
      accessibleName={`Carga (${weightUnit})`}
      labelSuffix={<span className={cardStyles.fieldHint}>{loadSuffix ? `${weightUnit} ${loadSuffix}` : weightUnit}</span>}
      value={kg == null ? null : fromKg(kg, weightUnit)}
      valid={(typed) => typed >= 0}
      onCommit={(typed) => onCommit(toKg(typed, weightUnit))}
      step={loadStepperStep(weightUnit, loadIncrementKg)}
      min={0}
      decimalScale={DISPLAY_DECIMALS[weightUnit]}
      full
    />
  );
}

/**
 * Os controles da execução com os valores gravados, todos com a regra de `CommitField`
 * (recarga com um número ainda sendo digitado perde só esse número).
 */
function CorrectionFields({
  record,
  onChange,
  weightUnit,
  loadIncrementKg,
  loadSuffix,
}: LoadProps & { record: IntensiveSetRecord; onChange: (patch: RecordPatch) => void }) {
  return (
    <>
      <div className={`${cardStyles.fieldGrid} ${cardStyles.fieldGrid2} ${cardStyles.fieldGridKeep2}`}>
        <CommitField
          label="Repetições"
          value={record.reps}
          valid={(reps) => reps >= MIN_REPS_INPUT}
          onCommit={(reps) => onChange({ reps })}
          step={1}
          min={0}
          decimalScale={0}
        />
        <CommitField
          label="RPE"
          value={record.rpe}
          // Fora da escala sem blur (o campo ainda não recortou): fica o anterior.
          valid={(rpe) => rpe >= RPE_TARGET_SCALE.min && rpe <= RPE_TARGET_SCALE.max}
          onCommit={(rpe) => onChange({ rpe })}
          step={RPE_TARGET_SCALE.step}
          min={RPE_TARGET_SCALE.min}
          max={RPE_TARGET_SCALE.max}
          decimalScale={1}
        />
      </div>
      <GuidedLoadField
        kg={record.weightKg}
        weightUnit={weightUnit}
        loadIncrementKg={loadIncrementKg}
        loadSuffix={loadSuffix}
        onCommit={(weightKg) => onChange({ weightKg })}
      />
    </>
  );
}

/** Etapa guiada: o que foi lançado em uma linha; "Corrigir" abre os controles ali mesmo. */
function RecordSummary({
  record,
  summaryId,
  onChange,
  ...load
}: LoadProps & { record: IntensiveSetRecord; summaryId: string; onChange: (patch: RecordPatch) => void }) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const panel = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    // No painel, não num input: o teclado do celular não sobe sozinho sobre o relógio.
    if (open) panel.current?.focus();
  }, [open]);
  const text = [
    record.reps != null ? `${record.reps} reps` : 'Repetições pendentes',
    record.rpe != null ? `RPE ${record.rpe.toLocaleString('pt-BR')}` : null,
    record.weightKg != null
      ? // Mesmo número do campo de carga logo abaixo.
        `${fromKg(record.weightKg, load.weightUnit).toLocaleString('pt-BR', { maximumFractionDigits: 3, useGrouping: false })} ${load.weightUnit}${load.loadSuffix ? ` ${load.loadSuffix}` : ''}`
      : null,
  ]
    .filter(Boolean)
    .join(' · ');
  return (
    <>
      <div className={styles.recordSummary}>
        <span id={summaryId} className={styles.recordSummaryText} data-testid="intensive-record-summary">
          {text}
        </span>
        <button
          ref={button}
          type="button"
          className={styles.editButton}
          aria-expanded={open}
          aria-controls={open ? panelId : undefined}
          aria-describedby={summaryId}
          aria-label={open ? 'Fechar correção do lançamento' : 'Corrigir repetições, RPE e carga'}
          onClick={() => {
            setOpen(!open);
            if (open) button.current?.focus();
          }}
          data-testid="intensive-record-correct"
        >
          {open ? 'Fechar' : 'Corrigir'}
        </button>
      </div>
      {open && (
        <div ref={panel} id={panelId} tabIndex={-1} role="group" aria-label="Correção do lançamento" className={styles.recordFields} data-testid="intensive-record-fields">
          <CorrectionFields record={record} onChange={onChange} {...load} />
        </div>
      )}
    </>
  );
}

/** Desta abertura da tela: quando abriu e as pausas já avisadas (o componente remonta a cada transição). */
export type PauseSignal = { openedAt: number; done: Set<string> };

/**
 * Transição entre etapas (rest-pause / drop set): o registro da etapa que acabou,
 * corrigível (`UPDATE_RECORD`) — no drop set, Repetições e RPE abertos; na guiada,
 * resumo com "Corrigir" (também a carga). Com pausa (`state.pause`): contagem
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
  weightUnit,
  loadIncrementKg,
  loadSuffix,
}: LoadProps & {
  state: IntensiveStagesState;
  profile: IntensiveProfile;
  dispatch: (event: IntensiveStagesEvent) => void;
  iconActions?: WorkoutIconAction[];
  pauseSignal?: PauseSignal;
}) {
  const titleRef = useFocusOnMount<HTMLHeadingElement>();
  const summaryId = useId();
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
        <h2
          id="intensive-stage-rest-title"
          ref={titleRef}
          tabIndex={-1}
          className={styles.screenTitle}
          aria-describedby={guided && record ? summaryId : undefined}
        >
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
        {record &&
          (guided ? (
            <RecordSummary
              record={record}
              summaryId={summaryId}
              weightUnit={weightUnit}
              loadIncrementKg={loadIncrementKg}
              loadSuffix={loadSuffix}
              onChange={(patch) => dispatch({ type: 'UPDATE_RECORD', clientKey: record.clientKey, ...patch })}
            />
          ) : (
            <IntensiveRecordFields
              record={record}
              onChange={(patch) => dispatch({ type: 'UPDATE_RECORD', clientKey: record.clientKey, ...patch })}
            />
          ))}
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
