'use client';

import { IconCheck } from '@tabler/icons-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { getAdvancedTechniqueApplicationNoun } from '@/lib/advanced-techniques';
import { newIdempotencyKey } from '@/lib/exercise-cards';
import type { WeightUnit } from '@/lib/weight-units';
import {
  intensiveRestSeconds,
  intensiveStagesInitialPause,
  intensiveStagesLabel,
  type IntensivePlannedLoad,
  type IntensiveProfile,
  type IntensiveSetRecord,
  type IntensiveStagesEvent,
  type IntensiveStagesState,
} from '@/lib/workout-mode-intensive';
import type { LoadAdjustSource } from '@/lib/workout-mode-load-suggestions';
import { RPE_TARGET_SCALE } from '@/lib/workout-plan-template-form';
import {
  IntensivePrescribedTarget,
  IntensiveSyncNotice,
  IntensiveTapGuard,
  MIN_REPS_INPUT,
  useFocusOnMount,
} from './IntensiveRest';
import { IntensiveLoadField } from './IntensiveSetEntry';
import { GuidedLoadField, IntensiveStageRest, type PauseSignal } from './IntensiveStageRest';
import { QuickLoadAdjustment } from './QuickLoadAdjustment';
import { SteppedField } from './SetLoggerCard';
import { TechniqueFrame, techniqueFrameLabel } from './TechniqueFrame';
import type { WorkoutIconAction } from './ui/IconAction';
import { EquipmentSwapButton } from './ui/ExerciseTitleRow';
import { WorkoutActionBar } from './ui/WorkoutActionBar';
import styles from './intensive.module.css';
import cardStyles from './workout-mode.module.css';

/** Rótulo da origem da carga da etapa (o que vai em `load_adjust_source`). */
export function applicationLoadSourceText(source: LoadAdjustSource | null): string | null {
  if (source === 'protocol') return 'redução prevista pelo protocolo';
  if (source === 'fatigue') return 'redução extra por fadiga';
  if (source === 'manual') return 'carga editada';
  return null;
}

/** Todos os registros já gravados ou na fila offline: só então o resumo (lido do servidor) pode ser pedido. */
export function stagesRecordsLeft(
  records: ReadonlyArray<Pick<IntensiveSetRecord, 'clientKey' | 'sync'>>,
  left: ReadonlySet<string>,
): boolean {
  return records.every((record) => record.sync === 'saved' || left.has(record.clientKey));
}

/**
 * "Encerrar" nas etapas guiadas: eventos que as levam ao fim sem gravar o que
 * falta. Fora da pausa o `CONFIRM_STAGE` é ignorado; cada `SKIP_STAGE` avança uma.
 */
export function stagesExitEvents(
  state: Pick<IntensiveStagesState, 'currentStage' | 'totalStages'>,
  now: number,
): IntensiveStagesEvent[] {
  const missing = Math.max(0, state.totalStages - state.currentStage + 1);
  return [{ type: 'CONFIRM_STAGE', now }, ...Array.from({ length: missing }, () => ({ type: 'SKIP_STAGE' as const, now }))];
}

/** `endPending`: etapas guiadas concluídas cujo fim (resumo e transição) ainda não rodou. Vai salvo com elas. */
/** `endReleased`: "Seguir sem esperar" rodou o fim antes de o registro sair. */
export type HeldStagesState = IntensiveStagesState & { endPending?: boolean; endReleased?: boolean };

export function stagesEndPending(state: IntensiveStagesState | undefined): boolean {
  return (state as HeldStagesState | undefined)?.endPending === true;
}

/** Tempo de tela (não é regra de motor): espera pelo POST antes de oferecer "Seguir sem esperar". */
export const STAGES_END_WAIT_MS = 6_000;

/** Fim liberado sem esperar: o item conta como feito enquanto o registro não for recusado. */
export function stagesEndReleased(state: IntensiveStagesState | undefined): boolean {
  return (
    state?.phase === 'CONCLUIDA' &&
    (state as HeldStagesState).endReleased === true &&
    state.records.every((record) => record.sync !== 'error')
  );
}

type Props = {
  state: IntensiveStagesState;
  profile: IntensiveProfile;
  /** Carga da etapa atual: `intensiveStagePlannedLoad(state, { profile, protocolKg, key: stageKey })`. */
  planned: IntensivePlannedLoad;
  /** Chave do ajuste da etapa atual (`intensiveApplicationKey(item, âncora, etapa)`). */
  stageKey: string;
  /** `set_number` físico da próxima linha gravada. */
  nextSetNumber: number;
  weightUnit: WeightUnit;
  loadIncrementKg: number | null | undefined;
  loadSuffix?: string | null;
  dispatch: (event: IntensiveStagesEvent) => void;
  onRetry: (clientKey: string) => void;
  /** "Seguir sem esperar": roda já o fim pendente; o registro continua no envio de sempre. */
  onStopWaiting?: () => void;
  error?: string | null;
  /**
   * "Pular {etapa}": recebe o `SKIP_STAGE` já montado com `phase`/`stage` da
   * tela (toque repetido é ignorado pelo reducer) e deve repassá-lo ao
   * reducer das etapas. Ausente = o card despacha o evento em `dispatch`.
   */
  onSkipApplication?: (event: Extract<IntensiveStagesEvent, { type: 'SKIP_STAGE' }>) => void;
  iconActions?: WorkoutIconAction[];
  beforeActions?: ReactNode;
  /** Nome do equipamento como botão de troca (mesmo handler do "Trocar"); sem os dois, não aparece. */
  equipmentName?: string | null;
  onEquipmentSwap?: () => void;
  /** Vaga fixa do topo: o rótulo da técnica guiada não some ao rolar. */
  headerSlot?: HTMLElement | null;
  /** Ver `IntensiveStageRest`. */
  pauseSignal?: PauseSignal;
};

function StageEntry({
  state,
  profile,
  planned,
  stageKey,
  nextSetNumber,
  weightUnit,
  loadIncrementKg,
  loadSuffix,
  dispatch,
  error,
  onSkipApplication,
  iconActions,
  beforeActions,
  equipmentName,
  onEquipmentSwap,
}: Omit<Props, 'onRetry' | 'onStopWaiting'>) {
  const titleRef = useFocusOnMount<HTMLHeadingElement>();
  const [clientKey] = useState(newIdempotencyKey);
  const sent = useRef(false);
  const noun = getAdvancedTechniqueApplicationNoun(profile.techniqueCode);
  const sourceText = applicationLoadSourceText(planned.source);
  const guided = profile.guidedStages;
  // Guiada: repetições nascem vazias (nada inventado); o RPE é sugerido com o alvo.
  const [reps, setReps] = useState<number | null>(null);
  const [rpe, setRpe] = useState<number | null>(profile.targetRpe);
  const missingReps = guided && !(reps != null && reps >= MIN_REPS_INPUT);
  const ofNoun = `${/^(Série|Repetição)/.test(noun) ? 'da' : 'do'} ${noun.toLowerCase()}`;

  function complete() {
    if (sent.current || missingReps) return;
    sent.current = true;
    const pause = intensiveRestSeconds(profile);
    dispatch({
      type: 'COMPLETE_STAGE',
      clientKey,
      setNumber: nextSetNumber,
      now: Date.now(),
      planned,
      pauseSeconds: pause > 0 ? pause : null,
      ...(guided ? { reps, rpe } : {}),
    });
  }

  function skip() {
    const event = { type: 'SKIP_STAGE' as const, now: Date.now(), phase: state.phase, stage: state.currentStage };
    if (onSkipApplication) onSkipApplication(event);
    else dispatch(event);
  }

  const canUndo = state.adjustment?.key === stageKey && state.adjustment.undo.length > 0;

  return (
    <IntensiveTapGuard state={state}>
      <section className={`${styles.card} ${styles.screen}`} aria-labelledby="intensive-stage-title" data-testid="intensive-application">
        {/* Guiada: o nome da técnica já está no rótulo fixo do topo; reps e RPE vêm logo após o título. */}
        {!guided && <span className={styles.headline}>{profile.techniqueName}</span>}
        <h2
          id="intensive-stage-title"
          ref={titleRef}
          tabIndex={-1}
          className={guided ? `${styles.stepTitle} ${styles.stepTitleGuided}` : styles.stepTitle}
          data-testid="intensive-application-label"
        >
          {intensiveStagesLabel(state)}
        </h2>
        {guided && (
          <div
            className={`${cardStyles.fieldGrid} ${cardStyles.fieldGrid2} ${cardStyles.fieldGridKeep2}`}
            data-testid="intensive-stage-entry"
          >
            <SteppedField label="Repetições" value={reps} onChange={setReps} step={1} min={0} decimalScale={0} />
            <SteppedField
              label="RPE"
              value={rpe}
              onChange={setRpe}
              step={RPE_TARGET_SCALE.step}
              min={RPE_TARGET_SCALE.min}
              max={RPE_TARGET_SCALE.max}
              decimalScale={1}
            />
          </div>
        )}
        {/* Guiada: o alvo fica junto do RPE que ele orienta, visível sem rolar. */}
        {guided && <IntensivePrescribedTarget profile={profile} />}
        {equipmentName && onEquipmentSwap && (
          <EquipmentSwapButton
            equipmentName={equipmentName}
            onClick={onEquipmentSwap}
            className={styles.equipmentSwap}
            testId="intensive-equipment-swap"
          />
        )}
        {guided ? (
          <GuidedLoadField
            kg={planned.kg}
            weightUnit={weightUnit}
            loadIncrementKg={loadIncrementKg}
            loadSuffix={loadSuffix}
            onCommit={(kg) => dispatch({ type: 'ADJUST_STAGE_LOAD', key: stageKey, base: planned, kg, source: 'manual' })}
          />
        ) : (
          <IntensiveLoadField
            kg={planned.kg}
            weightUnit={weightUnit}
            loadIncrementKg={loadIncrementKg}
            loadSuffix={loadSuffix}
            label={`Carga ${ofNoun}`}
            onChange={(kg) => dispatch({ type: 'ADJUST_STAGE_LOAD', key: stageKey, base: planned, kg, source: 'manual' })}
          />
        )}
        {/* Guiada: a linha fica reservada; surgir entre o toque e o clique empurrava os atalhos. */}
        {(guided || sourceText) && (
          <span className={styles.info} data-testid={sourceText ? 'intensive-application-source' : undefined}>
            {sourceText ?? '\u00a0'}
          </span>
        )}
        {profile.allowsFatigueDrop && (
          // Passos (−1 incremento, −5%, −10%) e a conta vêm do espelho do dono (`session_loads.quick_load_adjust`).
          <QuickLoadAdjustment
            plannedKg={planned.kg}
            weightUnit={weightUnit}
            loadIncrementKg={loadIncrementKg}
            loadSuffix={loadSuffix}
            label={`Carga ${ofNoun}`}
            canUndo={canUndo}
            // Guiada: o valor e a edição já são o campo de carga logo acima.
            shortcutsOnly={guided}
            onAdjust={(kg, source) => dispatch({ type: 'ADJUST_STAGE_LOAD', key: stageKey, base: planned, kg, source })}
            onUndo={() => dispatch({ type: 'UNDO_STAGE_LOAD', key: stageKey })}
          />
        )}
        {!guided && <IntensivePrescribedTarget profile={profile} />}
      </section>
      {beforeActions}
      <WorkoutActionBar
        primaryLabel={`Concluir ${noun.toLowerCase()}`}
        primaryIcon={<IconCheck size={20} />}
        onPrimary={complete}
        primaryTestId="intensive-application-complete"
        primaryDisabled={missingReps}
        notice={
          error ? (
            <span role="alert" data-testid="intensive-application-error">
              {error}
            </span>
          ) : missingReps ? (
            <span data-testid="intensive-reps-hint">Informe as repetições para concluir.</span>
          ) : null
        }
        iconActions={iconActions}
        secondary={[{ key: 'skip-application', label: `Pular ${noun.toLowerCase()}`, onClick: skip, testId: 'intensive-skip-application' }]}
      />
    </IntensiveTapGuard>
  );
}

/** CONCLUIDA: aviso simples; guiada, com saída quando o registro é recusado ou demora. */
function StagesDone({ state, profile, onRetry, onStopWaiting, iconActions }: Props) {
  // Guiada com o último registro recusado: o fim espera o envio; sem isto a tela ficaria sem saída.
  const failed = profile.guidedStages ? state.records.filter((record) => record.sync === 'error') : [];
  const waiting =
    profile.guidedStages &&
    failed.length === 0 &&
    stagesEndPending(state) &&
    state.records.some((record) => record.sync === 'saving');
  const [waitedLong, setWaitedLong] = useState(false);
  useEffect(() => {
    if (!waiting) return undefined;
    const id = window.setTimeout(() => setWaitedLong(true), STAGES_END_WAIT_MS);
    return () => window.clearTimeout(id);
  }, [waiting]);
  const slow = waiting && waitedLong && onStopWaiting != null;
  // Só "Pular": trocar cancelaria o item e o registro ficaria sem reenvio.
  const exits = iconActions?.filter((action) => action.key === 'skip');
  return (
    <>
      <IntensiveSyncNotice records={state.records} onRetry={onRetry} />
      <section className={styles.card} role="status" data-testid="intensive-stages-done">
        <span className={styles.headline}>{profile.techniqueName}</span>
        <span className={styles.info}>
          {failed.length > 0
            ? 'Falta salvar o registro para concluir o exercício.'
            : slow
              ? 'O registro ainda está sendo salvo.'
              : 'Técnica concluída. Seguindo para o próximo passo…'}
        </span>
      </section>
      {failed.length > 0 ? (
        <WorkoutActionBar
          primaryLabel="Tentar de novo"
          onPrimary={() => failed.forEach((record) => onRetry(record.clientKey))}
          iconActions={exits}
        />
      ) : slow ? (
        <WorkoutActionBar primaryLabel="Seguir sem esperar" onPrimary={onStopWaiting} iconActions={exits} />
      ) : null}
    </>
  );
}

/**
 * Etapas da técnica no Modo Intensivo (drop set / rest-pause), pelo estado
 * `intensiveStagesReducer`: na ETAPA, "Drop/Mini-bloco X de Y" em destaque, a
 * carga da etapa com ajuste e "Concluir" (`COMPLETE_STAGE`, registra com os
 * valores iniciais); na TRANSICAO, `IntensiveStageRest` (drop set: registro
 * aberto; guiada: resumo com "Corrigir"; e pausa ou confirmação); na PAUSA_INICIAL, a mesma tela de pausa sem
 * registro. CONCLUIDA mostra um aviso simples (a tela dona segue quando a
 * atividade atualizar; offline, o aviso evita a tela em branco).
 * Etapas guiadas (#701): repetições e RPE são lançados na execução e a técnica
 * inteira fica emoldurada (`TechniqueFrame`).
 * Não grava nada: a tela dona envia o que `intensiveOutbox(state)` apontar.
 */
export function IntensiveApplicationCard({ onRetry, onStopWaiting, ...props }: Props) {
  const { state, profile } = props;
  if (state.phase === 'CONCLUIDA') return <StagesDone {...props} onRetry={onRetry} onStopWaiting={onStopWaiting} />;
  const inPause = state.phase === 'TRANSICAO' || intensiveStagesInitialPause(state) != null;
  return (
    <div className={profile.guidedStages ? styles.guided : styles.tapGuard}>
      {profile.guidedStages && <TechniqueFrame label={techniqueFrameLabel(state, profile)} headerSlot={props.headerSlot} />}
      <IntensiveSyncNotice
        records={state.records}
        onRetry={onRetry}
        // Na execução o erro sai na barra de ações; na pausa guiada (onde se corrige), aqui.
        correctionError={inPause && profile.guidedStages ? props.error : null}
      />
      {inPause ? (
        <IntensiveStageRest
          key={state.transitionKey ?? state.pause?.key ?? ''}
          state={state}
          profile={props.profile}
          dispatch={props.dispatch}
          iconActions={props.iconActions}
          pauseSignal={props.pauseSignal}
          weightUnit={props.weightUnit}
          loadIncrementKg={props.loadIncrementKg}
          loadSuffix={props.loadSuffix}
        />
      ) : (
        <StageEntry key={state.currentStage} {...props} />
      )}
    </div>
  );
}
