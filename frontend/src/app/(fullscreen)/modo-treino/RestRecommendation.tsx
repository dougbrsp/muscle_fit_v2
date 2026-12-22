'use client';

import { Button, Loader } from '@mantine/core';
import {
  IconAlertTriangle,
  IconCircleCheck,
  IconEqual,
  IconSparkles,
  IconTrendingDown,
  IconTrendingUp,
} from '@tabler/icons-react';
import { useId, useRef, useState } from 'react';
import { loadAdjustmentText } from '@/lib/set-engine-status';
import { hasSides, type SideField } from '@/lib/set-sides';
import { DISPLAY_DECIMALS, loadStepperStep, type WeightUnit } from '@/lib/weight-units';
import {
  restSetDraftFrom,
  restSetPatchBody,
  restSetSummary,
  type RestSetDraft,
  type RestSetPatchBody,
  type RestSetValues,
} from '@/lib/workout-mode-rest-set-edit';
import { aiTipView } from '@/lib/workout-mode-execution-view';
import type { RestSavedSetView } from '@/lib/workout-mode-rest-view';
import type { SetEvaluationResult } from '@/lib/workout-mode-types';
import { WM_COLOR } from './ui/workout-mode-css-vars';
import { SteppedField } from './SetLoggerCard';
import { ClampText } from './ui/ClampText';
import { SpeechReplayButton } from './SpeechReplayButton';
import { StatusChip } from './ui/StatusChip';
import styles from './workout-mode.module.css';

/** Cor CSS de um selo do motor (nome de cor do Mantine vindo de `set-engine-status`). */
function mantineColor(name: string): string {
  return `var(--mantine-color-${name}-4)`;
}

const DIRECTION_ICONS = { UP: IconTrendingUp, HOLD: IconEqual, DOWN: IconTrendingDown } as const;

/** Edição da série executada no descanso (reps, carga, RPE). */
export type RestSetEditProps = {
  /** Valores gravados (carga em kg). */
  values: RestSetValues;
  weightUnit: WeightUnit;
  loadIncrementKg?: number | null;
  /** Envia só o corpo alterado; rejeita com `Error(mensagem)` quando falha. */
  onSave: (body: RestSetPatchBody) => Promise<void>;
  /** Só para teste de renderização estática. */
  startOpen?: boolean;
  initialError?: string | null;
};

/**
 * Resumo da série gravada + botão "Editar" + editor inline. O relógio do
 * descanso não depende deste componente: continua correndo com o editor
 * aberto. Erro fica no editor e os valores mostrados seguem os gravados.
 */
export function RestSavedSetEditor({
  values,
  weightUnit,
  loadIncrementKg,
  onSave,
  startOpen = false,
  initialError = null,
}: RestSetEditProps) {
  const [editing, setEditing] = useState(startOpen);
  const [draft, setDraft] = useState<RestSetDraft>(() => restSetDraftFrom(values, weightUnit));
  const [saving, setSaving] = useState(false);
  // Trava síncrona: `saving` só vale após o re-render (duplo toque reenviaria).
  const savingRef = useRef(false);
  const [error, setError] = useState<string | null>(initialError);
  const summary = restSetSummary(values, weightUnit);
  // #612: série unilateral edita reps/RPE por lado; os oficiais são do servidor.
  const sidesMode = hasSides(values);
  const editSide = (field: SideField, value: number | null) => setDraft((current) => ({ ...current, [field]: value }));
  const loadField = (
    <SteppedField
      label="Carga"
      accessibleName={`Carga (${weightUnit})`}
      labelSuffix={<span className={styles.fieldHint}>{weightUnit}</span>}
      value={draft.weight}
      onChange={(value) => setDraft((current) => ({ ...current, weight: value }))}
      step={loadStepperStep(weightUnit, loadIncrementKg)}
      min={0}
      decimalScale={DISPLAY_DECIMALS[weightUnit]}
      suffix=""
    />
  );

  function open() {
    setDraft(restSetDraftFrom(values, weightUnit));
    setError(null);
    setEditing(true);
  }

  async function save() {
    const body = restSetPatchBody(values, draft, weightUnit);
    if (Object.keys(body).length === 0) {
      setEditing(false);
      return;
    }
    if (savingRef.current) return;
    savingRef.current = true;
    setSaving(true);
    setError(null);
    try {
      await onSave(body);
      setEditing(false);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Não foi possível corrigir a série.');
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <div data-testid="rest-set-edit">
      <div className={styles.engineLine}>
        <span data-testid="rest-set-summary">{summary.text}</span>
        {!editing && (
          <button type="button" className={styles.textToggle} onClick={open} data-testid="rest-set-edit-open">
            Editar
          </button>
        )}
      </div>
      {editing && (
        <div role="group" aria-label="Editar série executada" data-testid="rest-set-editor">
          {sidesMode ? (
            // Mesmo padrão do `SetLoggerCard` (M102): reps e RPE por lado, carga única.
            <div className={styles.sideStack} data-testid="rest-set-edit-sides">
              {(
                [
                  ['left', 'Esquerdo', 'esquerdo', 'reps_left', 'rpe_left'],
                  ['right', 'Direito', 'direito', 'reps_right', 'rpe_right'],
                ] as const
              ).map(([key, title, name, repsField, rpeField]) => (
                <div
                  key={key}
                  className={styles.sideGroup}
                  role="group"
                  aria-label={`Lado ${name}`}
                  data-testid={`rest-set-edit-side-${key}`}
                >
                  <span className={styles.sideGroupTitle}>{title}</span>
                  <div className={`${styles.fieldGrid} ${styles.fieldGrid2} ${styles.fieldGridKeep2}`}>
                    <SteppedField
                      label="Reps"
                      accessibleName={`Repetições do lado ${name}`}
                      value={draft[repsField] ?? null}
                      onChange={(value) => editSide(repsField, value)}
                      step={1}
                      min={0}
                      decimalScale={0}
                    />
                    <SteppedField
                      label="RPE"
                      accessibleName={`RPE do lado ${name}`}
                      value={draft[rpeField] ?? null}
                      onChange={(value) => editSide(rpeField, value)}
                      step={0.5}
                      min={0}
                      decimalScale={1}
                    />
                  </div>
                </div>
              ))}
              <div className={styles.fieldGrid}>{loadField}</div>
            </div>
          ) : (
            <div className={styles.fieldGrid}>
              <SteppedField
                label="Reps"
                value={draft.reps}
                onChange={(value) => setDraft((current) => ({ ...current, reps: value }))}
                step={1}
                min={0}
                decimalScale={0}
              />
              {loadField}
              <SteppedField
                label="RPE"
                value={draft.rpe}
                onChange={(value) => setDraft((current) => ({ ...current, rpe: value }))}
                step={0.5}
                min={0}
                decimalScale={1}
              />
            </div>
          )}
          {error && (
            <p role="alert" data-testid="rest-set-edit-error" style={{ color: WM_COLOR.danger }}>
              {error}
            </p>
          )}
          <div className={styles.chipRow}>
            <Button size="sm" onClick={() => void save()} loading={saving} data-testid="rest-set-edit-save">
              Salvar
            </Button>
            <Button
              size="sm"
              variant="default"
              disabled={saving}
              onClick={() => {
                setEditing(false);
                setError(null);
              }}
              data-testid="rest-set-edit-cancel"
            >
              Cancelar
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * "SÉRIE SALVA" + selos do motor + a regra do motor para a próxima série
 * (`next_set_load`) num card só (PR4: compacto). A ação ("Aumentar carga")
 * e o motivo ficam numa linha com "ver mais", que abre a explicação da
 * regra no lugar. Tudo pronto em `restSavedSetView`; sem série gravada ou
 * sem recomendação, a parte correspondente some (nunca card vazio).
 *
 * `loadShownElsewhere`: a carga da próxima série JÁ está no relógio do
 * descanso (`RestTimerHero`) — aqui ela não se repete. Sem ela no relógio
 * (ex.: série medida), a carga do motor aparece junto da ação.
 */
export function RestSavedSetPanel({
  view,
  loadShownElsewhere = false,
  edit = null,
}: {
  view: RestSavedSetView;
  loadShownElsewhere?: boolean;
  /** Série executada + editor; só com série gravada e elegível (ver `canEditRestSet`). */
  edit?: RestSetEditProps | null;
}) {
  const [open, setOpen] = useState(false);
  const explanationId = useId();
  if (!view.showSavedChip && view.badges.length === 0 && !view.engine && !edit) return null;
  const engine = view.engine;
  const DirectionIcon = engine?.direction ? DIRECTION_ICONS[engine.direction] : IconEqual;
  const reason = engine?.reason || '';

  return (
    <section className={styles.engineCard} aria-label="Série salva e recomendação do motor" data-testid="rest-saved-set">
      {(view.showSavedChip || view.badges.length > 0) && (
        <div className={styles.chipRow}>
          {view.showSavedChip && (
            <StatusChip
              icon={<IconCircleCheck size={14} />}
              label="Série salva"
              color={WM_COLOR.success}
              testId="set-saved-chip"
              size="sm"
            />
          )}
          {view.badges.map((badge) => (
            <StatusChip key={badge.label} label={badge.label} color={mantineColor(badge.color)} size="sm" />
          ))}
        </div>
      )}

      {edit && <RestSavedSetEditor {...edit} />}

      {engine && (
        <div data-testid="engine-next-set">
          <div className={styles.engineLine}>
            <span
              className={styles.engineAction}
              style={{ color: mantineColor(engine.color) }}
              data-testid="engine-next-set-summary"
            >
              <DirectionIcon size={18} aria-hidden="true" />
              <span>
                <span className={styles.srOnly}>Regra do motor para a próxima série: </span>
                {engine.actionLabel}
                {!loadShownElsewhere && engine.loadText ? ` → ${engine.loadText}` : ''}
              </span>
            </span>
            {(reason || engine.explanation) && (
              <>
                <p className={styles.clampText} style={{ color: WM_COLOR.textMuted, lineHeight: 1.6 }}>
                  {reason}
                </p>
                {engine.explanation && (
                  <button
                    type="button"
                    className={styles.textToggle}
                    style={{ lineHeight: 1.6 }}
                    aria-expanded={open}
                    aria-controls={explanationId}
                    onClick={() => setOpen((value) => !value)}
                  >
                    {open ? 'ver menos' : 'ver mais'}
                  </button>
                )}
              </>
            )}
          </div>
          {engine.explanation && (
            <p id={explanationId} className={styles.engineExplanation} hidden={!open}>
              {engine.explanation}
            </p>
          )}
        </div>
      )}
    </section>
  );
}

/**
 * Card da IA por série, separado do motor: só com o toggle "IA por série"
 * ligado e com resposta real (carregando, indisponível ou o texto). Toggle
 * desligado ou avaliação sem texto: nada (ver `aiTipView`). PR4: uma linha
 * com "ver mais"; as notas de corte (RPE/carga) abrem junto.
 */
export function RestAiEvaluationCard({
  enabled,
  loading,
  error,
  result,
  jobId,
}: {
  enabled: boolean;
  loading: boolean;
  error: boolean;
  result: SetEvaluationResult | null;
  // #626: só com a resposta falada ligada ("Ouvir de novo").
  jobId?: string | null;
}) {
  if (!enabled) return null;
  const tip = aiTipView(enabled, result);
  if (!loading && !error && !tip) return null;
  const loadNotes = (result?.load_adjustments || [])
    .map((adjustment) => loadAdjustmentText(adjustment))
    .filter((text): text is string => Boolean(text));
  const lead = <span className={styles.tipTitle}>IA:</span>;

  return (
    <section
      className={`${styles.tipRow} ${styles.tipRowAi}`}
      aria-label="Avaliação da IA"
      data-testid="rest-ai-card"
      aria-busy={loading}
    >
      <span className={styles.tipIcon} aria-hidden="true">
        <IconSparkles size={18} />
      </span>
      <div className={styles.tipBody}>
        {loading && (
          <div className={styles.aiTipStatus}>
            <Loader size="xs" color="mf" /> Avaliando série com IA...
          </div>
        )}
        {!loading && error && (
          <div className={styles.aiTipStatus}>
            <IconAlertTriangle size={16} aria-hidden="true" /> Avaliação de IA indisponível para esta série.
          </div>
        )}
        {!loading && !error && tip && (
          <ClampText lead={lead} text={tip.note}>
            {tip.realignedByEngine && (
              <span className={styles.aiTipFootnote} style={{ display: 'block' }} data-testid="rest-ai-engine-note">
                A carga da próxima série segue a regra do motor.
              </span>
            )}
            {/* PR-14 (§5.7): cortes do servidor na sugestão da IA, com o porquê. */}
            {(result?.clamps || []).map((clamp) => (
              <span
                key={`${clamp.field}-${clamp.from}-${clamp.to}`}
                className={styles.aiTipFootnote}
                style={{ display: 'block' }}
              >
                RPE sugerido limitado por segurança: {clamp.from} → {clamp.to}
              </span>
            ))}
            {loadNotes.map((text) => (
              <span key={text} className={styles.aiTipFootnote} style={{ display: 'block' }}>
                {text}
              </span>
            ))}
          </ClampText>
        )}
      </div>
      {!loading && !error && tip && <SpeechReplayButton jobId={jobId} />}
    </section>
  );
}
