'use client';

import { useEffect, useId, useRef, useState, type MutableRefObject, type ReactNode } from 'react';
import { notifications } from '@mantine/notifications';
import { Alert, Badge, Box, Button, Group, Paper, Stack, Switch, Text, Title, UnstyledButton } from '@mantine/core';
import { formatRestSeconds } from '@/lib/template-time-estimate';
import { plannedOptionForWeek } from './weekOverviewModel';
import { effectiveItemGoal, itemFieldPlaceholders } from '@/lib/training-goals';
import type { ItemState, SlotState } from '@/lib/workout-plan-template-form';
import { BRAND } from '@/theme';
import {
  blockOn,
  blockIncomplete,
  blockTogglePatch,
  INCOMPLETE_BLOCK_NOTICE,
  canOpenAdvanced,
  clearsBlock,
  exerciseBadges,
  exerciseSummary,
  exerciseTime,
  advancedOptionView,
  routeAdvancedPatch,
  executionLines,
  hasPrepAndTechnique,
  shouldClosePrepOnExternalChange,
  type AdvancedBlock,
  type BlockMemory,
} from './advancedEditorModel';
import {
  FeelerFields,
  ItemRpeField,
  PeakField,
  PrioritizeCheckbox,
  TechniqueFields,
  WarmupFields,
  WorkPrescriptionFields,
  type EquipmentCardContext,
} from './ItemEditForm';
import { StrengthSetPlanTable } from './StrengthSetPlanTable';
import { placeSafetyWarnings } from './itemEditFormModel';
import { ItemSafetyWarnings } from './ItemSafetyWarnings';
import { READ_ONLY_ITEM_NOTICE } from './itemSidePanelState';
import { dayLabel } from './weekOverviewModel';

/** O que o builder entrega à vista (o painel completa com o rascunho, a aplicação e o contexto). */
export type AdvancedViewProps = {
  slot: SlotState;
  slotIndex: number;
  itemTitle: (item: ItemState) => string;
  /** Semana da prévia (1-based): define a opção do exercício que a edição mostra (#507). */
  week: number;
  techniqueLabel: (code: string) => string | null;
  /** Valores guardados ao desligar um bloco (`${localId}:${bloco}`), vivos durante a sessão do editor. */
  memory: MutableRefObject<Map<string, BlockMemory>>;
  /** Troca de exercício sem fechar a vista; o builder aplica a edição pendente antes. */
  onSelectItem: (itemLocalId: string) => void;
  /** "Concluir exercício": volta ao editor com o mesmo exercício (o builder aplica antes). */
  onDone: () => void;
};

type Props = AdvancedViewProps & {
  selectionKey: string;
  /** Rascunho do painel (mesmo base/draft/flush da Fase 1). */
  item: ItemState;
  pending: boolean;
  readOnly: boolean;
  volumeMode: 'equipment_series' | 'percent_budget';
  equipmentContext: EquipmentCardContext;
  onUpdate: (patch: Partial<ItemState>) => void;
};

const COLUMN = { minHeight: 0, minWidth: 0, overflowY: 'auto' } as const;

function Block({
  n,
  title,
  on,
  onToggle,
  children,
  always,
}: {
  n: number;
  title: string;
  on: boolean;
  onToggle?: (on: boolean) => void;
  children?: ReactNode;
  /** Campos do bloco que valem com ele desligado (pico de contração no bloco 4). */
  always?: ReactNode;
}) {
  const id = useId();
  return (
    <Paper
      withBorder
      radius="md"
      p="sm"
      role="group"
      aria-labelledby={id}
      style={{ background: 'var(--mf-card)', borderColor: on ? 'var(--mf-accent)' : 'var(--mf-hairline)' }}
      data-testid="advanced-block"
    >
      <Group justify="space-between" wrap="nowrap" mb={on && children ? 'xs' : 0}>
        <Text id={id} component="h5" fw={700} size="sm" style={{ margin: 0 }}>
          Bloco {n} · {title}
        </Text>
        {onToggle && (
          <Switch size="sm" checked={on} onChange={(e) => onToggle(e.currentTarget.checked)} aria-label={`Ligar ${title}`} />
        )}
      </Group>
      {on && children}
      {always}
    </Paper>
  );
}

/** Edição avançada do exercício (#499): lista do dia, 4 blocos e resumo "como o aluno executa". Só desktop. */
export function AdvancedItemEditor(props: Props) {
  const { slot, slotIndex, item, readOnly, volumeMode, equipmentContext: ctx, onUpdate, techniqueLabel, week } = props;
  // #507: semana de opção 2 ou 3 mostra e grava os parâmetros da opção; a opção 1 segue o item.
  const option = plannedOptionForWeek(item, week).option;
  const optionMode = option >= 2;
  const view = optionMode ? advancedOptionView(item, option) : item;
  const onOptionUpdate = (patch: Partial<ItemState>) => {
    const routed = optionMode ? routeAdvancedPatch(item, option, patch) : patch;
    if (optionMode && 'measure' in patch && Object.keys(routed).length === 0) {
      notifications.show({ color: 'yellow', message: 'A medida Tempo não pode ser usada só nesta opção. Mude a medida do item na opção 1.' });
    }
    onUpdate(routed);
  };
  const headingRef = useRef<HTMLHeadingElement>(null);
  // Técnica ligada sem nenhuma escolhida ainda (só abre o Select); zera ao trocar de exercício.
  const [techOpen, setTechOpen] = useState(false);
  // Aquecimento/ajuste ligados sem reps (aberto na tela, sem valer para o aluno); zera ao trocar de exercício.
  const [prepOpen, setPrepOpen] = useState({ warmup: false, feeler: false });
  useEffect(() => {
    setTechOpen(false);
    setPrepOpen({ warmup: false, feeler: false });
  }, [item.localId]);
  // Desfazer (mudança externa) que zera os três campos fecha o bloco; mudanças do próprio editor mantêm o aberto.
  const ownChange = useRef({ warmup: false, feeler: false });
  const warmupVals = [item.warmup_sets_count, item.warmup_reps, item.warmup_rest_seconds];
  const feelerVals = [item.feeler_set_sets_count, item.feeler_set_reps, item.feeler_set_rest_seconds];
  const prevVals = useRef({ warmup: warmupVals, feeler: feelerVals });
  useEffect(() => {
    for (const [block, vals] of [['warmup', warmupVals], ['feeler', feelerVals]] as const) {
      const prev = prevVals.current[block];
      if (vals.every((v, i) => v === prev[i])) continue;
      if (shouldClosePrepOnExternalChange(prev, vals, ownChange.current[block])) setPrepOpen((o) => ({ ...o, [block]: false }));
      ownChange.current[block] = false;
    }
    prevVals.current = { warmup: warmupVals, feeler: feelerVals };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...warmupVals, ...feelerVals]);
  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  const withPrep = hasPrepAndTechnique(volumeMode, item);
  const techShown = withPrep && (blockOn(item, 'technique') || techOpen);
  const prepShown = (block: 'warmup' | 'feeler') => blockOn(item, block) || prepOpen[block];
  const prepNotice = (block: 'warmup' | 'feeler') =>
    blockIncomplete(item, block, prepShown(block)) ? INCOMPLETE_BLOCK_NOTICE[block] : null;
  const warningsAt = placeSafetyWarnings(ctx.safetyWarnings, { technique: techShown, rpe: true });
  const goal = effectiveItemGoal(ctx.trainingGoals, item.training_goal, ctx.templateGoal ?? null);
  const placeholders = itemFieldPlaceholders(goal);
  const time = exerciseTime(item, week);
  const title = props.itemTitle(item);
  const day = `${dayLabel(slotIndex)}${slot.name ? ` — ${slot.name}` : ''}`;

  const toggle = (block: AdvancedBlock, on: boolean) => {
    const key = `${item.localId}:${block}`;
    const { patch, remember } = blockTogglePatch(item, block, on, props.memory.current.get(key));
    if (remember) props.memory.current.set(key, remember);
    if (block === 'technique') setTechOpen(on);
    else setPrepOpen((prev) => ({ ...prev, [block]: on }));
    if (block !== 'technique') markOwn(block, patch);
    if (Object.keys(patch).length > 0) onUpdate(patch);
  };

  // Só marca se o patch muda algum valor (senão o efeito não roda e a marca ficaria obsoleta).
  const markOwn = (block: 'warmup' | 'feeler', patch: Partial<ItemState>) => {
    if (Object.entries(patch).some(([k, v]) => item[k as keyof ItemState] !== v)) ownChange.current[block] = true;
  };

  // Limpar as reps com o bloco ligado: o bloco segue aberto na tela, incompleto (com o aviso junto às Reps).
  const updatePrep = (block: 'warmup' | 'feeler') => (patch: Partial<ItemState>) => {
    if (clearsBlock(item, block, patch)) setPrepOpen((prev) => ({ ...prev, [block]: true }));
    markOwn(block, patch);
    onUpdate(patch);
  };

  // Limpar o Select da técnica = desligar o bloco (zera aplicações e pausa e guarda para religar).
  const updateTechnique = (patch: Partial<ItemState>) => {
    if ('advanced_technique' in patch && patch.advanced_technique == null) toggle('technique', false);
    else onUpdate(patch);
  };

  return (
    <Paper
      withBorder
      radius="md"
      component="section"
      aria-labelledby="advanced-editor-title"
      data-testid="advanced-item-editor"
      style={{ display: 'flex', flexDirection: 'column', height: '100%', background: 'var(--mf-bg)', borderColor: 'var(--mf-hairline)' }}
    >
      <Group justify="space-between" wrap="wrap" gap="xs" p="sm" style={{ borderBottom: `1px solid var(--mf-hairline)` }}>
        <Box style={{ minWidth: 0 }}>
          <Title order={4} id="advanced-editor-title" ref={headingRef} tabIndex={-1} style={{ outline: 'none', overflowWrap: 'anywhere' }}>
            {day} › {title}
          </Title>
          <Text size="xs" c="dimmed" role="status" data-testid="advanced-editor-pending">
            Edição avançada ·{' '}
            {readOnly ? 'somente leitura' : props.pending ? 'aplica ao trocar de exercício ou concluir' : '✓ Aplicado'}
          </Text>
        </Box>
        {/* Fora do fieldset: em leitura dá para navegar e sair. */}
        <Button variant="gradient" gradient={BRAND.gradient} className="mf-button-primary" onClick={props.onDone}>
          Concluir exercício
        </Button>
      </Group>

      <Box
        style={{
          flex: 1,
          minHeight: 0,
          display: 'grid',
          // Pisos menores + overflowX: perto de 992 px a vista não ganha scroll horizontal da página.
          gridTemplateColumns: 'minmax(180px, 240px) minmax(0, 1fr) minmax(200px, 280px)',
          overflowX: 'auto',
          gridTemplateRows: 'minmax(0, 1fr)',
          gap: 'var(--mantine-spacing-md)',
          padding: 'var(--mantine-spacing-sm)',
        }}
      >
        <Box style={COLUMN} component="nav" aria-label={`Exercícios de ${day}`}>
          <Text size="xs" fw={700} tt="uppercase" c="dimmed" mb={6}>
            Exercícios do dia
          </Text>
          <Stack gap={6}>
            {slot.items.map((raw, i) => {
              const it = raw.localId === item.localId ? item : raw;
              const selected = it.localId === item.localId;
              const enabled = canOpenAdvanced(volumeMode, it);
              const name = props.itemTitle(it);
              return (
                <UnstyledButton
                  key={it.localId}
                  aria-current={selected ? 'true' : undefined}
                  disabled={!enabled}
                  title={enabled ? undefined : 'Cardio não tem edição avançada'}
                  onClick={() => !selected && props.onSelectItem(it.localId)}
                  className="mantine-focus-auto"
                  data-testid="advanced-day-item"
                  style={{
                    borderRadius: 6,
                    padding: '6px 8px',
                    border: `1px solid ${selected ? 'var(--mf-accent)' : 'var(--mf-border-input)'}`,
                    background: selected ? 'var(--mf-surface)' : 'var(--mf-surface-muted)',
                    // 2px de forma no claro (1px de borda + 1px inset, sem layout shift); escuro intacto
                    boxShadow: selected ? 'inset 0 0 0 1px light-dark(var(--mf-accent), transparent)' : undefined,
                    opacity: enabled ? 1 : 0.5,
                    cursor: enabled ? 'pointer' : 'not-allowed',
                  }}
                >
                  <Text size="sm" fw={600} style={{ overflowWrap: 'anywhere' }}>
                    {i + 1} · {name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {exerciseSummary(it, techniqueLabel, week)}
                  </Text>
                  <Group gap={4} mt={2} wrap="wrap">
                    {exerciseBadges(it, techniqueLabel).map((b) => (
                      <Badge key={b.key} size="xs" variant="light" color={b.key === 'technique' ? 'grape' : 'mf'}>
                        {b.label}
                      </Badge>
                    ))}
                  </Group>
                </UnstyledButton>
              );
            })}
          </Stack>
        </Box>

        <Box style={COLUMN}>
          {/* Campos remontam por exercício (inputs com rascunho local); fieldset desabilita tudo em leitura. */}
          <fieldset key={props.selectionKey} disabled={readOnly} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
            <Stack gap="sm">
              {readOnly && <Alert color="gray">{READ_ONLY_ITEM_NOTICE}</Alert>}
              <ItemSafetyWarnings warnings={warningsAt.top} />
              {optionMode && (
                <Text size="xs" c="dimmed" data-testid="advanced-shared-note">
                  Semana da opção {option}: séries, RPE, descanso e medida valem só para ela. Reps, aquecimento, séries de ajuste,
                  técnica, tempo por série, priorizado e pico valem para todas as opções.
                </Text>
              )}
              {withPrep && (
                <Block
                  n={1}
                  title="Aquecimento"
                  on={prepShown('warmup')}
                  onToggle={(on) => toggle('warmup', on)}
                >
                  <WarmupFields item={item} onUpdate={updatePrep('warmup')} repsNotice={prepNotice('warmup')} advanced />
                </Block>
              )}
              {withPrep && (
                <Block
                  n={2}
                  title="Séries de ajuste"
                  on={prepShown('feeler')}
                  onToggle={(on) => toggle('feeler', on)}
                >
                  <FeelerFields item={item} onUpdate={updatePrep('feeler')} repsNotice={prepNotice('feeler')} advanced />
                </Block>
              )}
              <Block n={withPrep ? 3 : 1} title="Séries válidas" on>
                <Stack gap="xs">
                  {ctx.strength && (
                    <StrengthSetPlanTable rows={item.set_plan ?? []} onChange={(rows) => onUpdate({ set_plan: rows })} />
                  )}
                  {!(ctx.strength && (item.set_plan?.length ?? 0) > 0) && (
                    <>
                      <WorkPrescriptionFields item={view} onUpdate={onOptionUpdate} placeholders={placeholders} />
                      <ItemRpeField item={view} onUpdate={onOptionUpdate} hint={placeholders?.rpe} />
                      <ItemSafetyWarnings warnings={warningsAt.rpe} />
                    </>
                  )}
                  <PrioritizeCheckbox item={item} onUpdate={onUpdate} />
                </Stack>
              </Block>
              {withPrep ? (
                <Block
                  n={4}
                  title="Técnica de intensificação"
                  on={techShown}
                  onToggle={(on) => toggle('technique', on)}
                  always={
                    <Box mt="xs">
                      <PeakField item={item} onUpdate={onUpdate} />
                    </Box>
                  }
                >
                  <TechniqueFields item={item} onUpdate={updateTechnique} warnings={warningsAt.technique} goal={goal} />
                </Block>
              ) : (
                <Text size="xs" c="dimmed">
                  Aquecimento, séries de ajuste e técnica só existem com medida por repetições.
                </Text>
              )}
            </Stack>
          </fieldset>
        </Box>

        <Box style={COLUMN} component="aside" aria-label="Como o aluno executa">
          <Text size="xs" fw={700} tt="uppercase" c="dimmed" mb={6}>
            Como o aluno executa
          </Text>
          {(item.alternatives?.length ?? 0) > 0 && (
            <Text size="xs" c="dimmed" mb={6} data-testid="advanced-editing-option">
              Editando a opção {option}
            </Text>
          )}
          <Paper withBorder radius="md" p="sm" style={{ background: 'var(--mf-card)', borderColor: 'var(--mf-hairline)' }}>
            <Stack gap="xs">
              {executionLines(view, withPrep, techniqueLabel, time).map((l) => (
                <Box key={l.key} data-testid="advanced-execution-line">
                  <Group justify="space-between" wrap="nowrap" gap="xs">
                    <Text size="sm" fw={600}>
                      {l.title}
                    </Text>
                    {l.seconds > 0 && (
                      <Text size="xs" c="dimmed">
                        ~{formatRestSeconds(l.seconds)}
                      </Text>
                    )}
                  </Group>
                  <Text size="xs" c="dimmed">
                    {l.detail}
                  </Text>
                </Box>
              ))}
              <Group justify="space-between" pt="xs" style={{ borderTop: `1px solid var(--mf-hairline)` }}>
                <Text size="sm">Tempo estimado neste exercício</Text>
                <Text size="sm" fw={700} data-testid="advanced-exercise-time">
                  ~{formatRestSeconds(time.totalSeconds)}
                </Text>
              </Group>
              {time.hasEstimatedReps && (
                <Text size="xs" c="dimmed">
                  Sem alvo de reps: a estimativa usa o padrão do tempo de treino.
                </Text>
              )}
            </Stack>
          </Paper>
        </Box>
      </Box>
    </Paper>
  );
}
