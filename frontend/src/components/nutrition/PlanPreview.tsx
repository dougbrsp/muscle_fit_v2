'use client';

import { Alert, Badge, Button, Card, Group, Modal, SimpleGrid, Stack, Text, Title } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { IconAlertTriangle, IconCheck, IconRefresh } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AdaptiveEnergyStatus } from './AdaptiveEnergyCard';
import { NutritionLimitations } from './NutritionLimitations';
import { PlanComparison } from './PlanComparison';
import { TdeeBreakdown } from './TdeeBreakdown';
import { SubjectCard } from './SubjectCard';
import { WeekTargetsTable } from './WeekTargetsTable';
import { WeeklyBalanceTable } from './WeeklyBalanceTable';
import { formatNumberOrDash } from '@/lib/format';
import {
  nutritionErrorCode,
  nutritionErrorInfo,
  planPreviewQuery,
  publishNutritionPlan,
  recomputeNutritionTargets,
} from '@/lib/nutrition-api';
import {
  BMR_FORMULA_OPTIONS,
  PROJECTION_STATUS_OPTIONS,
  RANGE_STATUS_OPTIONS,
  NEAT_TDEE_MODE,
  TDEE_MODE_OPTIONS,
  TRAINING_KCAL_NATURE_OPTIONS,
  calorieBalanceDirection,
  nutritionLabel,
  nutritionNotice,
} from '@/lib/nutrition-constants';
import { formatGrams, formatKcal, formatShareAsPercent, weekdayShort } from '@/lib/nutrition-format';
import { DayFatSummary, withoutDayWarnings } from './PlanCycleDays';
import { formatBalancePercent, formatGPerKg, NEAT_STEPS_MISSING_CODE, NEAT_STEPS_SOURCE_HINT, targetsChangedKeys } from '@/lib/nutrition-plan-form';
import type {
  NutritionCalorieBalanceReference,
  NutritionGoal,
  NutritionManualCheck,
  NutritionPlan,
  NutritionProjection,
  NutritionPublishResponse,
  NutritionTargetDetail,
} from '@/lib/nutrition-types';
import { formatDateBR } from '@/lib/physical-indicators-types';

function Line({ label, value }: { label: string; value: string }) {
  return (
    <Group justify="space-between" wrap="nowrap" gap="xs">
      <Text size="sm" c="dimmed">
        {label}
      </Text>
      <Text size="sm" c="var(--mf-ink)" ta="right">
        {value}
      </Text>
    </Group>
  );
}

/** Meta de hoje com cada etapa do motor: TMB -> treino -> TDEE -> alvo -> macros. */
export function TodayTargetCard({
  target,
  usageLabel,
  configuredRate = null,
}: {
  target: NutritionTargetDetail;
  usageLabel?: string | null;
  /** Ritmo semanal que o plano configurou (`weekly_rate_share`), ao lado do `rate_applied` do motor. */
  configuredRate?: number | null;
}) {
  const natureza = nutritionLabel(TRAINING_KCAL_NATURE_OPTIONS, target.training.kcal_nature);
  const fator = formatNumberOrDash(target.tdee.activity_factor, 3);
  // Diferença REAL para o gasto (já com gramas manuais, ciclo e prioridade), calculada pelo motor.
  const delta = target.kcal_delta;
  return (
    <Card withBorder radius="md" bg="var(--mf-surface)">
      <Stack gap={6}>
        <Title order={4} c="var(--mf-ink)">
          Meta de hoje
        </Title>
        {usageLabel && (
          <Badge color="blue" variant="outline" style={{ alignSelf: 'flex-start' }} data-testid="plano-uso-adaptativo">
            {usageLabel}
          </Badge>
        )}
        <Line
          label={`TMB (${nutritionLabel(BMR_FORMULA_OPTIONS, target.bmr.formula) ?? '-'})`}
          value={formatKcal(target.bmr.kcal)}
        />
        <Line
          label={`Gasto do treino${natureza ? ` (${natureza})` : ''}`}
          value={target.training_known ? formatKcal(target.training.kcal) : 'A definir'}
        />
        <Line
          label={`Gasto total (${nutritionLabel(TDEE_MODE_OPTIONS, target.tdee.mode) ?? '-'}${target.tdee.mode === NEAT_TDEE_MODE ? '' : ` · fator ${fator}`})`}
          value={formatKcal(target.tdee.kcal)}
        />
        {target.tdee.neat_label && (
          <Text size="xs" c="dimmed" data-testid="plano-neat-rotulo">
            {target.tdee.neat_label}
          </Text>
        )}
        <TdeeBreakdown breakdown={target.tdee_breakdown} />
        {target.energy && <AdaptiveEnergyStatus state={target.energy} />}
        <Line
          label="Alvo calórico"
          value={`${formatKcal(target.kcal)}${delta == null ? '' : ` (${delta > 0 ? '+' : ''}${formatNumberOrDash(delta, 0)})`}`}
        />
        <Line label="Proteína" value={formatGrams(target.protein_g)} />
        <Line label="Carboidrato" value={formatGrams(target.carbs_g)} />
        <Line label="Gordura" value={formatGrams(target.fat_g)} />
        <Line label="Fibra" value={formatGrams(target.fiber_g)} />
        <Line label="Proteína por refeição" value={formatGrams(target.protein_per_meal_g)} />
        {target.scale_comparison?.warn && (
          <Text size="xs" c="yellow">
            {nutritionNotice('scale_bmr_deviation')} ({formatKcal(target.scale_comparison.scale_kcal)})
          </Text>
        )}
        {/* Configurado (plano) × efetivo (motor, depois dos limites), lado a lado como vieram; nada é recalculado. */}
        {/* Só com o efetivo: o plano de manutenção/ganho herda `weekly_rate_share`, que não vale para ele. */}
        {target.kcal_target.rate_applied != null && (
          <>
            {configuredRate != null && (
              <Line label="Ritmo de perda configurado" value={`${formatShareAsPercent(configuredRate, 2)} do peso por semana`} />
            )}
            <Line
              label="Ritmo de perda efetivo"
              value={`${formatShareAsPercent(target.kcal_target.rate_applied, 2)} do peso por semana`}
            />
          </>
        )}
        <NutritionLimitations items={target.kcal_target.clamped_by} title="Ajustes do motor" tone="info" />
      </Stack>
    </Card>
  );
}

export function GoalCard({ goal }: { goal: NutritionGoal }) {
  return (
    <Card withBorder radius="md" bg="var(--mf-surface)">
      <Stack gap={6}>
        <Title order={4} c="var(--mf-ink)">
          Meta de composição
        </Title>
        <Line
          label={`% de gordura alvo${goal.goal_body_fat_is_default ? ' (padrão do motor)' : ''}`}
          value={goal.goal_body_fat_percent == null ? '-' : `${formatNumberOrDash(goal.goal_body_fat_percent, 1)}%`}
        />
        <Line
          label="Peso com a massa magra atual"
          value={goal.target_weight_for_goal_kg == null ? '-' : `${formatNumberOrDash(goal.target_weight_for_goal_kg, 1)} kg`}
        />
        <Line label="Peso-alvo informado" value={goal.goal_weight_kg == null ? '-' : `${formatNumberOrDash(goal.goal_weight_kg, 1)} kg`} />
        {goal.should_stop && (
          <Text size="xs" c="yellow">
            {nutritionNotice('phase_should_stop')}
          </Text>
        )}
      </Stack>
    </Card>
  );
}

/**
 * Projeção até o alvo (`phases.project_goal`): prazo, data e quanto do caminho já foi feito, tudo
 * calculado pela API. Alvo de %G supõe a massa magra atual constante, então o prazo é um limite
 * inferior (`is_minimum_estimate`) e a tela diz isso.
 */
export function ProjectionCard({ projection }: { projection: NutritionProjection }) {
  const projetado = projection.status === 'projected';
  return (
    <Card withBorder radius="md" bg="var(--mf-surface)">
      <Stack gap={6}>
        <Title order={4} c="var(--mf-ink)">
          Projeção até o alvo
        </Title>
        <Line label="Situação" value={nutritionLabel(PROJECTION_STATUS_OPTIONS, projection.status) ?? '-'} />
        {projection.target_weight_kg != null && (
          <Line label="Peso em que o alvo se cumpre" value={`${formatNumberOrDash(projection.target_weight_kg, 1)} kg`} />
        )}
        {projection.weeks != null && (
          <Line
            label={projection.is_minimum_estimate ? 'Prazo (no mínimo)' : 'Prazo'}
            value={`${formatNumberOrDash(projection.weeks, 1)} semana(s)`}
          />
        )}
        {projection.eta_date && (
          <Line label={projection.is_minimum_estimate ? 'Chegada (a partir de)' : 'Chegada'} value={formatDateBR(projection.eta_date)} />
        )}
        {projection.progress_percent != null && (
          <Line label="Já percorrido" value={`${formatNumberOrDash(projection.progress_percent, 0)}%`} />
        )}
        {projetado && projection.weekly_rate_share != null && (
          <Line label="Ritmo considerado" value={`${formatNumberOrDash(projection.weekly_rate_percent, 2)}% do peso por semana`} />
        )}
        {projection.is_minimum_estimate && (
          <Text size="xs" c="yellow">
            Estimativa mínima: supõe que sua massa magra atual não muda. Se ela mudar, o prazo real tende a ser maior.
          </Text>
        )}
        <NutritionLimitations items={projection.reason_items} title="Premissas e limites" tone="info" />
      </Stack>
    </Card>
  );
}

/** Gramas manuais contra as faixas do motor: o que está dentro, o que salva com aviso. */
export function ManualCheckCard({ check }: { check: NutritionManualCheck }) {
  return (
    <Card withBorder radius="md" bg="var(--mf-surface)">
      <Stack gap={6}>
        <Title order={4} c="var(--mf-ink)">
          Gramas manuais
        </Title>
        <Line label="Energia resultante" value={formatKcal(check.kcal)} />
        {check.fields.map((campo) => (
          <div key={campo.field}>
            <Line label={campo.label} value={nutritionLabel(RANGE_STATUS_OPTIONS, campo.status) ?? campo.status} />
            {campo.code_items.map((item) => (
              <Text key={item.code} size="xs" c="yellow">
                {item.label}
              </Text>
            ))}
          </div>
        ))}
      </Stack>
    </Card>
  );
}

/**
 * Conta do ajuste calórico percentual (#372) com os valores DA API: gasto e peso de referência que o motor usou,
 * o percentual, a meta e os macros em gramas de hoje. Nada é calculado aqui.
 */
export function CalorieBalanceCard({
  balance,
  target,
  strategy,
}: {
  balance: NutritionCalorieBalanceReference;
  target: NutritionTargetDetail;
  strategy: string;
}) {
  // Gordura em g/kg de nível de plano (#450): sem `share`, só meta, peso de referência e macros em gramas.
  const comAjuste = balance.share != null;
  const peso = balance.weight_kg == null ? '-' : `${formatNumberOrDash(balance.weight_kg, 1)} kg`;
  return (
    <Card withBorder radius="md" bg="var(--mf-surface)" data-testid="ajuste-percentual-conta">
      <Stack gap={6}>
        <Title order={4} c="var(--mf-ink)">
          {comAjuste ? 'Ajuste calórico percentual' : 'Gordura em g/kg'}
        </Title>
        {comAjuste && <Line label="Gasto de referência (manutenção)" value={formatKcal(balance.tdee_kcal)} />}
        {comAjuste && <Line label={calorieBalanceDirection(strategy) ?? 'Ajuste'} value={`${formatBalancePercent(balance.share)} do gasto`} />}
        <Line label="Meta de calorias" value={formatKcal(target.kcal)} />
        <Line
          label="Peso de referência"
          value={balance.weight_date ? `${peso} (registro de ${formatDateBR(balance.weight_date)})` : peso}
        />
        <Line label={`Proteína (${formatGPerKg(balance.protein_g_per_kg)})`} value={formatGrams(target.protein_g)} />
        <Line label={`Gordura (${formatGPerKg(balance.fat_g_per_kg)})`} value={formatGrams(target.fat_g)} />
        <Line label="Carboidrato" value={formatGrams(target.carbs_g)} />
        <Text size="xs" c="var(--mf-ink-2)">
          Meta de hoje calculada pelo motor. Ajustes e limites do motor aparecem em &quot;Meta de hoje&quot; e nos avisos abaixo.
        </Text>
      </Stack>
    </Card>
  );
}

type Props = {
  plan: NutritionPlan;
  /** Vigente que a tela mostra (null = nenhuma): o id vai na publicação (409 se mudou) e a versão na comparação. */
  currentPlan: { id: number; updated_at: string | null } | null;
  onPublished: (result: NutritionPublishResponse) => void;
  /** Outra publicação mudou a vigente (409 `publish_conflict`): a tela recarrega a lista. */
  onConflict?: () => void;
};

/**
 * Preview do plano (POST, sem gravar): sujeito, meta de hoje e os 7 dias da
 * semana atual, calculados pelo motor. 422 = faltam dados do perfil (lista
 * vinda da API). Rascunho pode ser publicado; o vigente pode ter as metas
 * recalculadas de hoje em diante.
 */
export function PlanPreview({ plan, currentPlan, onPublished, onConflict }: Props) {
  const qc = useQueryClient();
  const currentPlanId = currentPlan?.id ?? null;
  const [confirmOpened, { open: openConfirm, close: closeConfirm }] = useDisclosure(false);
  const isDraft = plan.state === 'draft';
  const isCurrent = plan.state === 'current';

  const previewQuery = useQuery(planPreviewQuery(plan));
  // O vigente vem da lista que a tela já carrega (sem ler o cache aqui).
  const comparar = isDraft && currentPlan != null && currentPlan.id !== plan.id ? currentPlan : null;

  const publishMutation = useMutation({
    mutationFn: () => publishNutritionPlan(plan.id, currentPlanId, plan.updated_at),
    onSuccess: (result) => {
      closeConfirm();
      onPublished(result);
    },
    onError: (erro) => {
      const codigo = nutritionErrorCode(erro);
      if (codigo === 'publish_conflict' || codigo === 'draft_changed') onConflict?.();
      // Rascunho alterado: fecha a confirmação para a pessoa rever o plano antes de publicar de novo.
      if (codigo === 'draft_changed') closeConfirm();
    },
  });

  const recomputeMutation = useMutation({
    mutationFn: (today: string) =>
      recomputeNutritionTargets({ user_id: plan.user_id, date_from: today, date_to: null }),
    onSuccess: async () => {
      // As metas mudaram: o plano em vigor, o diário e a semana lidos em cache ficam velhos.
      await Promise.all(targetsChangedKeys().map((queryKey) => qc.invalidateQueries({ queryKey })));
    },
  });

  if (previewQuery.isLoading) {
    return <Text c="var(--mf-ink-2)">Calculando...</Text>;
  }

  if (previewQuery.isError) {
    const info = nutritionErrorInfo(previewQuery.error, 'Não foi possível calcular o preview.');
    const faltamDados = nutritionErrorCode(previewQuery.error) === 'nutrition_subject_incomplete';
    return faltamDados ? (
      <NutritionLimitations items={info.items} title={info.message} tone="error" />
    ) : (
      <Alert color="red" icon={<IconAlertTriangle size={16} />}>
        {info.message}
      </Alert>
    );
  }

  const preview = previewQuery.data;
  if (!preview) return null;
  // #598: o bloco se repete em cada dia da prévia; lê do primeiro (ou da meta de hoje).
  const equilibrio = preview.week[0]?.weekly_balance ?? preview.target.weekly_balance ?? null;
  const diasExibidos = preview.week.filter((target) => !isDraft || preview.publish_days.includes(target.local_date));
  const publishError = publishMutation.isError ? nutritionErrorInfo(publishMutation.error, 'Não foi possível publicar.') : null;
  // #591: a API põe `neat_steps_missing` em `blocking`; a tela só lê `can_publish` e a frase de onde vêm os passos.
  const semPassos = preview.blocking.find((b) => b.code === NEAT_STEPS_MISSING_CODE);
  const podePublicar = preview.can_publish;
  const motivoBloqueio = semPassos ? `${semPassos.label} ${NEAT_STEPS_SOURCE_HINT}` : (preview.blocking[0]?.label ?? 'O motor bloqueou este plano.');
  const recomputeError = recomputeMutation.isError
    ? nutritionErrorInfo(recomputeMutation.error, 'Não foi possível recalcular.')
    : null;

  return (
    <Stack gap="md">
      <SimpleGrid cols={{ base: 1, md: 3 }} spacing="md">
        <SubjectCard
          subject={preview.subject}
          activityFactorLabel={preview.target.tdee.activity_factor_source === 'informed' ? (preview.target.tdee.activity_factor_label ?? null) : null}
          neatLabel={preview.target.tdee.neat_label ?? null}
        />
        <TodayTargetCard
          target={preview.target}
          usageLabel={preview.adjustment_usage_label}
          configuredRate={preview.plan.weekly_rate_share ?? plan.weekly_rate_share}
        />
        <GoalCard goal={preview.goal} />
      </SimpleGrid>
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
        <ProjectionCard projection={preview.projection} />
        {preview.manual_check && <ManualCheckCard check={preview.manual_check} />}
        {preview.calorie_balance && (
          <CalorieBalanceCard balance={preview.calorie_balance} target={preview.target} strategy={preview.plan.strategy ?? plan.strategy} />
        )}
      </SimpleGrid>
      {isDraft && <NutritionLimitations items={preview.blocking} title="Este plano não pode ser publicado" tone="error" />}
      <NutritionLimitations items={withoutDayWarnings(preview.warnings, diasExibidos)} title="Avisos do plano (não impedem publicar)" />

      <Title order={4} c="var(--mf-ink)">
        {isDraft ? 'Dias que o plano vai valer nesta semana' : 'Semana atual'}
      </Title>
      <WeekTargetsTable
        rows={diasExibidos
          .map((target) => ({ local_date: target.local_date, target }))}
        today={preview.today}
      />
      <Stack gap={4} data-testid="gordura-por-dia">
        {diasExibidos
          .map((target) => (
            <div key={target.local_date}>
              <Text size="xs" c="dimmed">
                {weekdayShort(target.local_date)} {formatDateBR(target.local_date).slice(0, 5)}
              </Text>
              <DayFatSummary target={target} />
            </div>
          ))}
      </Stack>
      {equilibrio && <WeeklyBalanceTable balance={equilibrio} />}
      <NutritionLimitations items={withoutDayWarnings(preview.limitations, diasExibidos)} title="Avisos do motor nesta semana" />
      {comparar && <PlanComparison plan={plan} current={comparar} enabled={previewQuery.isSuccess} />}

      {isDraft && (
        <Group
          justify="flex-end"
          style={{
            position: 'sticky',
            bottom: 'calc(var(--m-bottom-nav, 0px) + env(safe-area-inset-bottom))',
            zIndex: 5,
            background: 'var(--mf-card)',
            paddingTop: 'var(--mantine-spacing-xs)',
            paddingBottom: 'var(--mantine-spacing-xs)', // a safe-area já está no `bottom`
          }}
        >
          <Button
            color="mf"
            leftSection={<IconCheck size={16} />}
            onClick={openConfirm}
            disabled={!podePublicar}
            title={podePublicar ? undefined : motivoBloqueio}
          >
            Publicar plano
          </Button>
          {!podePublicar && (
            <Text size="xs" c="red" data-testid="plano-publicar-bloqueio">
              {motivoBloqueio}
            </Text>
          )}
        </Group>
      )}
      {isCurrent && (
        <Group justify="flex-end">
          <Button
            variant="light"
            color="mf"
            leftSection={<IconRefresh size={16} />}
            loading={recomputeMutation.isPending}
            onClick={() => recomputeMutation.mutate(preview.today)}
          >
            Recalcular metas a partir de hoje
          </Button>
        </Group>
      )}
      {recomputeMutation.isSuccess && (
        <Text size="sm" c="green">
          {recomputeMutation.data.targets.length} meta(s) recalculada(s) até {formatDateBR(recomputeMutation.data.date_to)}.
        </Text>
      )}
      {recomputeError && <NutritionLimitations items={recomputeError.items} title={recomputeError.message} tone="error" />}
      {recomputeError && recomputeError.items.length === 0 && (
        <Text c="red" size="sm">
          {recomputeError.message}
        </Text>
      )}

      {publishError && !confirmOpened && (
        <Text c="red" size="sm">
          {publishError.message}
        </Text>
      )}

      <Modal opened={confirmOpened} onClose={closeConfirm} title="Publicar plano" centered>
        <Stack gap="md">
          <Text size="sm">
            O plano passa a valer a partir de hoje ({formatDateBR(preview.today)}) e substitui o plano vigente.
            As metas de dias anteriores ficam como estão.
          </Text>
          {publishError && <NutritionLimitations items={publishError.items} title={publishError.message} tone="error" />}
          {publishError && publishError.items.length === 0 && (
            <Text c="red" size="sm">
              {publishError.message}
            </Text>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={closeConfirm}>
              Cancelar
            </Button>
            <Button color="mf" loading={publishMutation.isPending} onClick={() => publishMutation.mutate()}>
              Publicar
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
