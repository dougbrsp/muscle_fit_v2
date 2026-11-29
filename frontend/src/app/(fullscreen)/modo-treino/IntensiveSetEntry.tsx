'use client';

import { IconHourglass } from '@tabler/icons-react';
import { useRef, useState, type ReactNode } from 'react';
import { newIdempotencyKey } from '@/lib/exercise-cards';
import { formatWeight, fromKg, loadStepperStep, toKg, type WeightUnit } from '@/lib/weight-units';
import {
  intensiveBlockLabel,
  intensiveExtraRepsEnabled,
  intensiveRestSeconds,
  type IntensiveBlockState,
  type IntensiveEvent,
  type IntensiveProfile,
} from '@/lib/workout-mode-intensive';
import { DragNumberField } from './DragNumberField';
import { IntensivePrescribedTarget, IntensiveTapGuard, MIN_LOAD_INPUT, useFocusOnMount } from './IntensiveRest';
import { EquipmentSwapButton } from './ui/ExerciseTitleRow';
import type { WorkoutIconAction } from './ui/IconAction';
import { WorkoutActionBar } from './ui/WorkoutActionBar';
import styles from './intensive.module.css';

/** Texto digitado -> reps válidas (inteiro > 0) ou null (= pendente). Nunca 0 nem a meta. */
export function parseRepsInput(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const value = Number(trimmed);
  return Number.isInteger(value) && value > 0 ? value : null;
}

/** Texto do campo de RPE -> número enviado como `rpe`; vazio ou inválido = null. */
export function parseRpeInput(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const value = Number(trimmed.replace(',', '.'));
  return Number.isFinite(value) ? value : null;
}

/**
 * Carga em número grande, na unidade exibida, com o passo do equipamento
 * (`loadStepperStep`, o mesmo do registrador de série). Sem carga planejada
 * mostra "—" (nada de onde partir).
 */
export function IntensiveLoadField({
  kg,
  weightUnit,
  loadIncrementKg,
  loadSuffix = null,
  label = 'Carga',
  disabled = false,
  onChange,
}: {
  kg: number | null;
  weightUnit: WeightUnit;
  loadIncrementKg: number | null | undefined;
  loadSuffix?: string | null;
  label?: string;
  disabled?: boolean;
  onChange: (kg: number) => void;
}) {
  if (kg == null) {
    return (
      <div data-testid="intensive-planned-load">
        <span className={styles.tileLabel}>{label}</span>
        <div className={styles.load}>—</div>
      </div>
    );
  }
  return (
    <div data-testid="intensive-planned-load" data-load={formatWeight(kg, weightUnit)}>
      <DragNumberField
        label={label}
        value={fromKg(kg, weightUnit)}
        step={loadStepperStep(weightUnit, loadIncrementKg)}
        min={MIN_LOAD_INPUT}
        unit={loadSuffix ? `${weightUnit} ${loadSuffix}` : weightUnit}
        disabled={disabled}
        onChange={(value) => onChange(toKg(value, weightUnit))}
      />
    </div>
  );
}

/** Contador de "reps extras" (além da falha): cada toque soma uma; sem RPE. */
export function ExtraRepsTapper({ value, onChange }: { value: number; onChange: (next: number) => void }) {
  return (
    <div data-testid="intensive-extra-reps">
      <span className={styles.tileLabel}>Reps extras (além da falha)</span>
      <div className={styles.repsStepper}>
        <button
          type="button"
          className={styles.stepButton}
          aria-label="Remover rep extra"
          onClick={() => onChange(Math.max(0, value - 1))}
          disabled={value <= 0}
        >
          −
        </button>
        <span className={styles.repsInput} aria-live="polite" data-testid="intensive-extra-reps-value">
          {value}
        </span>
        <button
          type="button"
          className={styles.stepButton}
          aria-label="Somar rep extra"
          onClick={() => onChange(value + 1)}
          data-testid="intensive-extra-reps-add"
        >
          +1
        </button>
      </div>
    </div>
  );
}

type Props = {
  state: IntensiveBlockState;
  profile: IntensiveProfile;
  /** `set_number` físico da próxima série (`nextIntensiveSetNumber`, da tela dona). */
  nextSetNumber: number;
  weightUnit: WeightUnit;
  loadIncrementKg: number | null | undefined;
  loadSuffix?: string | null;
  dispatch: (event: IntensiveEvent) => void;
  /** Linha discreta antes do rodapé (ex.: próximo exercício). */
  beforeActions?: ReactNode;
  iconActions?: WorkoutIconAction[];
  notice?: ReactNode;
  /** Nome do equipamento atual e a troca; só aparece com os dois. */
  equipmentName?: string | null;
  onEquipmentClick?: () => void;
};

/**
 * Tela da série do bloco (remontada a cada série: `key={state.currentSet}`):
 * "Série X de Y" grande, a carga com ajuste (`ADJUST_LOAD`, origem manual) e o
 * botão grande "Iniciar descanso", que registra a série com os valores
 * iniciais e abre o descanso (`START_REST`). A chave de idempotência nasce uma
 * vez por série e o despacho acontece uma única vez (toque repetido não
 * grava outra série).
 */
export function IntensiveSetEntry({
  state,
  profile,
  nextSetNumber,
  weightUnit,
  loadIncrementKg,
  loadSuffix = null,
  dispatch,
  beforeActions = null,
  iconActions = [],
  notice = null,
  equipmentName = null,
  onEquipmentClick,
}: Props) {
  const titleRef = useFocusOnMount<HTMLHeadingElement>();
  const [clientKey] = useState(newIdempotencyKey);
  const [extraClientKey] = useState(newIdempotencyKey);
  const [extraReps, setExtraReps] = useState(0);
  const sent = useRef(false);
  const label = intensiveBlockLabel(state);
  const extraEnabled = intensiveExtraRepsEnabled(profile, state.currentSet, state.totalSets);

  function startRest() {
    if (sent.current) return;
    sent.current = true;
    dispatch({
      type: 'START_REST',
      clientKey,
      setNumber: nextSetNumber,
      now: Date.now(),
      restSeconds: intensiveRestSeconds(profile),
      ...(extraEnabled && extraReps > 0 ? { extraReps, extraClientKey } : {}),
    });
  }

  // Mesma trava do "Iniciar descanso": uma ação por série (a tela remonta por `key`); SKIP_SET não tem guarda de posição no estado.
  function skipSet() {
    if (sent.current) return;
    sent.current = true;
    dispatch({ type: 'SKIP_SET', now: Date.now() });
  }

  return (
    <IntensiveTapGuard state={state}>
      <section className={`${styles.card} ${styles.screen}`} aria-labelledby="intensive-set-title" data-testid="intensive-set-entry">
        <span className={styles.headline}>{profile.techniqueName}</span>
        <h2 id="intensive-set-title" ref={titleRef} tabIndex={-1} className={styles.stepTitle} data-testid="intensive-set-label">
          {label}
        </h2>
        {equipmentName && onEquipmentClick && (
          <EquipmentSwapButton
            equipmentName={equipmentName}
            onClick={onEquipmentClick}
            className={styles.equipmentSwap}
            testId="intensive-equipment-swap"
          />
        )}
        <IntensiveLoadField
          kg={state.planned.kg}
          weightUnit={weightUnit}
          loadIncrementKg={loadIncrementKg}
          loadSuffix={loadSuffix}
          onChange={(kg) => dispatch({ type: 'ADJUST_LOAD', kg, source: 'manual' })}
        />
        {extraEnabled && <ExtraRepsTapper value={extraReps} onChange={setExtraReps} />}
        <IntensivePrescribedTarget profile={profile} />
      </section>
      {beforeActions}
      <WorkoutActionBar
        primaryLabel="Iniciar descanso"
        primaryIcon={<IconHourglass size={20} />}
        onPrimary={startRest}
        primaryTestId="intensive-start-rest"
        notice={notice}
        iconActions={iconActions}
        secondary={[{ key: 'skip-set', label: 'Pular série', onClick: skipSet, testId: 'intensive-skip-set' }]}
      />
    </IntensiveTapGuard>
  );
}
