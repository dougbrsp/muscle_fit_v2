'use client';

import { IconCheck } from '@tabler/icons-react';
import { useRef, useState, type ReactNode } from 'react';
import { getAdvancedTechniqueApplicationNoun } from '@/lib/advanced-techniques';
import { newIdempotencyKey } from '@/lib/exercise-cards';
import type { WeightUnit } from '@/lib/weight-units';
import {
  intensiveRestSeconds,
  intensiveStagesInitialPause,
  intensiveStagesLabel,
  type IntensivePlannedLoad,
  type IntensiveProfile,
  type IntensiveStagesEvent,
  type IntensiveStagesState,
} from '@/lib/workout-mode-intensive';
import type { LoadAdjustSource } from '@/lib/workout-mode-load-suggestions';
import { IntensivePrescribedTarget, IntensiveSyncNotice, IntensiveTapGuard, useFocusOnMount } from './IntensiveRest';
import { IntensiveLoadField } from './IntensiveSetEntry';
import { IntensiveStageRest } from './IntensiveStageRest';
import { QuickLoadAdjustment } from './QuickLoadAdjustment';
import type { WorkoutIconAction } from './ui/IconAction';
import { EquipmentSwapButton } from './ui/ExerciseTitleRow';
import { WorkoutActionBar } from './ui/WorkoutActionBar';
import styles from './intensive.module.css';

/** Rótulo da origem da carga da etapa (o que vai em `load_adjust_source`). */
export function applicationLoadSourceText(source: LoadAdjustSource | null): string | null {
  if (source === 'protocol') return 'redução prevista pelo protocolo';
  if (source === 'fatigue') return 'redução extra por fadiga';
  if (source === 'manual') return 'carga editada';
  return null;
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
}: Omit<Props, 'onRetry'>) {
  const titleRef = useFocusOnMount<HTMLHeadingElement>();
  const [clientKey] = useState(newIdempotencyKey);
  const sent = useRef(false);
  const noun = getAdvancedTechniqueApplicationNoun(profile.techniqueCode);
  const sourceText = applicationLoadSourceText(planned.source);

  function complete() {
    if (sent.current) return;
    sent.current = true;
    const pause = intensiveRestSeconds(profile);
    dispatch({ type: 'COMPLETE_STAGE', clientKey, setNumber: nextSetNumber, now: Date.now(), planned, pauseSeconds: pause > 0 ? pause : null });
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
        <span className={styles.headline}>{profile.techniqueName}</span>
        <h2 id="intensive-stage-title" ref={titleRef} tabIndex={-1} className={styles.stepTitle} data-testid="intensive-application-label">
          {intensiveStagesLabel(state)}
        </h2>
        {equipmentName && onEquipmentSwap && (
          <EquipmentSwapButton
            equipmentName={equipmentName}
            onClick={onEquipmentSwap}
            className={styles.equipmentSwap}
            testId="intensive-equipment-swap"
          />
        )}
        <IntensiveLoadField
          kg={planned.kg}
          weightUnit={weightUnit}
          loadIncrementKg={loadIncrementKg}
          loadSuffix={loadSuffix}
          label={`Carga do ${noun.toLowerCase()}`}
          onChange={(kg) => dispatch({ type: 'ADJUST_STAGE_LOAD', key: stageKey, base: planned, kg, source: 'manual' })}
        />
        {sourceText && (
          <span className={styles.info} data-testid="intensive-application-source">
            {sourceText}
          </span>
        )}
        {profile.allowsFatigueDrop && (
          // Passos (−1 incremento, −5%, −10%) e a conta vêm do espelho do dono (`session_loads.quick_load_adjust`).
          <QuickLoadAdjustment
            plannedKg={planned.kg}
            weightUnit={weightUnit}
            loadIncrementKg={loadIncrementKg}
            loadSuffix={loadSuffix}
            label={`Carga do ${noun.toLowerCase()}`}
            canUndo={canUndo}
            onAdjust={(kg, source) => dispatch({ type: 'ADJUST_STAGE_LOAD', key: stageKey, base: planned, kg, source })}
            onUndo={() => dispatch({ type: 'UNDO_STAGE_LOAD', key: stageKey })}
          />
        )}
        <IntensivePrescribedTarget profile={profile} />
      </section>
      {beforeActions}
      <WorkoutActionBar
        primaryLabel={`Concluir ${noun.toLowerCase()}`}
        primaryIcon={<IconCheck size={20} />}
        onPrimary={complete}
        primaryTestId="intensive-application-complete"
        notice={
          error ? (
            <span role="alert" data-testid="intensive-application-error">
              {error}
            </span>
          ) : null
        }
        iconActions={iconActions}
        secondary={[{ key: 'skip-application', label: `Pular ${noun.toLowerCase()}`, onClick: skip, testId: 'intensive-skip-application' }]}
      />
    </IntensiveTapGuard>
  );
}

/**
 * Etapas da técnica no Modo Intensivo (drop set / rest-pause), pelo estado
 * `intensiveStagesReducer`: na ETAPA, "Drop/Mini-bloco X de Y" em destaque, a
 * carga da etapa com ajuste e "Concluir" (`COMPLETE_STAGE`, registra com os
 * valores iniciais); na TRANSICAO, `IntensiveStageRest` (registro editável e
 * pausa ou confirmação); na PAUSA_INICIAL, a mesma tela de pausa sem
 * registro. CONCLUIDA mostra um aviso simples (a tela dona segue quando a
 * atividade atualizar; offline, o aviso evita a tela em branco).
 * Não grava nada: a tela dona envia o que `intensiveOutbox(state)` apontar.
 */
export function IntensiveApplicationCard({ onRetry, ...props }: Props) {
  const { state } = props;
  if (state.phase === 'CONCLUIDA') {
    return (
      <>
        <IntensiveSyncNotice records={state.records} onRetry={onRetry} />
        <section className={styles.card} role="status" data-testid="intensive-stages-done">
          <span className={styles.headline}>{props.profile.techniqueName}</span>
          <span className={styles.info}>Técnica concluída. Seguindo para o próximo passo…</span>
        </section>
      </>
    );
  }
  const inPause = state.phase === 'TRANSICAO' || intensiveStagesInitialPause(state) != null;
  return (
    <>
      <IntensiveSyncNotice records={state.records} onRetry={onRetry} />
      {inPause ? (
        <IntensiveStageRest
          key={state.transitionKey ?? state.pause?.key ?? ''}
          state={state}
          profile={props.profile}
          dispatch={props.dispatch}
          iconActions={props.iconActions}
        />
      ) : (
        <StageEntry key={state.currentStage} {...props} />
      )}
    </>
  );
}
