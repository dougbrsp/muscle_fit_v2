'use client';

import { planPolicyLabel } from '@/lib/nutrition-cycle-policy';
import { Badge, Card, Group, SimpleGrid, Stack, Text, Title } from '@mantine/core';
import { formatFixed, formatNumberOrDash } from '@/lib/format';
import {
  ACTIVITY_LEVEL_OPTIONS,
  AUTO_TDEE_MODE,
  NEAT_TDEE_MODE,
  DEFAULT_ROUTINE_LEVEL,
  ROUTINE_LEVEL_OPTIONS,
  BMR_FORMULA_OPTIONS,
  DAY_KIND_OPTIONS,
  MANUAL_TRAINING_MODE_OPTIONS,
  MACRO_PRIORITY_OPTIONS,
  PLAN_STATE_OPTIONS,
  PROTEIN_BASIS_OPTIONS,
  STRATEGY_OPTIONS,
  TDEE_MODE_OPTIONS,
  WEEKDAY_OPTIONS,
  calorieBalanceDirection,
  nutritionLabel,
} from '@/lib/nutrition-constants';
import { formatShareAsPercent } from '@/lib/nutrition-format';
import { formatBalancePercent, formatGPerKg, KCAL_PER_STEP_DECIMALS } from '@/lib/nutrition-plan-form';
import { ADAPTIVE_TDEE_MODE, DEFAULT_WATCH_CALORIE_MODE, adaptiveLabel, type AdaptiveEnergyState } from '@/lib/nutrition-dashboard';
import { fmtInt } from '@/lib/dashboard-format';
import type { NutritionGoal, NutritionPlan } from '@/lib/nutrition-types';
import { formatDateBR } from '@/lib/physical-indicators-types';

const STATE_COLORS: Record<string, string> = { draft: 'gray', current: 'green', superseded: 'dark' };

export function PlanStateBadge({ state }: { state: string }) {
  return (
    <Badge color={STATE_COLORS[state] ?? 'gray'} variant="light">
      {nutritionLabel(PLAN_STATE_OPTIONS, state)}
    </Badge>
  );
}

function goalBodyFatText(plan: NutritionPlan, goal: NutritionGoal | null | undefined): string {
  // Com o resumo da API (`plan.goal_summary` do motor), mostra o valor efetivo e se é o default;
  // sem ele, só o que o plano fixou.
  const valor = goal ? goal.goal_body_fat_percent : plan.goal_body_fat_percent;
  if (valor == null) return '-';
  const texto = `${formatNumberOrDash(valor, 1)}%`;
  return goal?.goal_body_fat_is_default ? `${texto} (padrão do motor)` : texto;
}

/** Parâmetros do plano (só leitura), com os rótulos do motor. `goal` (opcional)
 * é o resumo da meta de composição que a API calculou para o aluno. */
export function PlanSummary({
  plan,
  goal,
  title = 'Plano',
  energy = null,
  activityFactorLabel = null,
  activityFactorSource = null,
  neatLabel = null,
}: {
  plan: NutritionPlan;
  goal?: NutritionGoal | null;
  title?: string;
  /** Retrato do gasto adaptativo (`target.energy`), quando a tela o tem; só exibe a confiança no adaptativo. */
  energy?: AdaptiveEnergyState | null;
  /** Rótulo pronto do fator (`target.tdee.activity_factor_label` da prévia, #587), quando a tela o tem. */
  activityFactorLabel?: string | null;
  /** Origem do fator na prévia: o rótulo da API só vale quando é 'informed'. */
  activityFactorSource?: string | null;
  /** Composição pronta do NEAT (`target.tdee.neat_label` da prévia, #591), quando a tela a tem. */
  neatLabel?: string | null;
}) {
  // #587: com o rótulo da API, ele; com fator informado sem prévia, o número gravado; senão o nível, como antes.
  const rotuloFator = activityFactorSource === 'informed' ? activityFactorLabel : null;
  const fatorInformado = plan.activity_factor != null ? formatNumberOrDash(plan.activity_factor, 2) : null; // só o número: o texto do rótulo é do backend
  const proteinBasis = nutritionLabel(PROTEIN_BASIS_OPTIONS, plan.protein_basis);
  const balanco = plan.calorie_balance ?? null;
  const linhas: { label: string; value: string }[] = [
    { label: 'Estratégia', value: nutritionLabel(STRATEGY_OPTIONS, plan.strategy) ?? '-' },
    {
      label: 'Proteína',
      value: `${formatNumberOrDash(plan.protein_g_per_kg, 2)}${proteinBasis ? ` ${proteinBasis}` : ''}`,
    },
    {
      label: 'Gordura',
      value: balanco ? formatGPerKg(balanco.fat_g_per_kg) : plan.fat_g_per_kg != null ? formatGPerKg(plan.fat_g_per_kg) : `${formatShareAsPercent(plan.fat_kcal_share)} das kcal`,
    },
  ];
  if (balanco) {
    linhas.push({
      label: 'Ajuste calórico',
      value: `${calorieBalanceDirection(plan.strategy) ?? 'Ajuste'} de ${formatBalancePercent(balanco.share)} do gasto`,
    });
  }
  if (plan.weekly_rate_share != null) {
    linhas.push({ label: 'Ritmo de perda', value: `${formatShareAsPercent(plan.weekly_rate_share, 2)} do peso por semana` });
  }
  if (plan.surplus_share != null) {
    linhas.push({ label: 'Superávit', value: `${formatShareAsPercent(plan.surplus_share)} do gasto${plan.advanced ? ' (avançado)' : ''}` });
  }
  if (plan.maintenance_kcal_adjust) {
    // Só aparece quando o check-in semanal moveu o ajuste (0 = a manutenção de sempre).
    const ajuste = plan.maintenance_kcal_adjust;
    linhas.push({ label: 'Ajuste da manutenção', value: `${ajuste > 0 ? '+' : ''}${formatNumberOrDash(ajuste, 0)} kcal por dia sobre o gasto` });
  }
  if (plan.carb_min_g_per_kg != null) {
    linhas.push({ label: 'Carboidrato mínimo', value: `${formatNumberOrDash(plan.carb_min_g_per_kg, 2)} g por kg de peso` });
  }
  if (plan.manual_targets) {
    const { protein_g: p, carb_g: c, fat_g: g } = plan.manual_targets;
    linhas.push({
      label: 'Gramas manuais',
      value: `Proteína ${formatNumberOrDash(p, 0)} g · Carboidrato ${formatNumberOrDash(c, 0)} g · Gordura ${formatNumberOrDash(g, 0)} g (${nutritionLabel(MANUAL_TRAINING_MODE_OPTIONS, plan.manual_targets.training_mode) ?? '-'})`,
    });
  } else if (!balanco) {
    // No ajuste percentual a prioridade não se aplica (a gordura é em g/kg).
    linhas.push({
      label: 'Prioridade de macros',
      value: nutritionLabel(MACRO_PRIORITY_OPTIONS, plan.macro_priority) ?? '-',
    });
  }
  if (plan.cycle_days) {
    const dias = plan.cycle_days;
    linhas.push({
      label: 'Dias de mais e menos gasto',
      value: WEEKDAY_OPTIONS.map((dia) => `${dia.label.slice(0, 3)}: ${nutritionLabel(DAY_KIND_OPTIONS, dias[dia.value]) ?? '-'}`).join(' · '),
    });
  }
  if (plan.weekly_balance_active) {
    const kcal = (v: number | null | undefined, vazio: string) => (v == null ? vazio : `${formatNumberOrDash(v, 0)} kcal`);
    linhas.push({
      label: 'Equilíbrio semanal',
      value: `Ligado · piso ${kcal(plan.weekly_balance_floor_kcal, 'TMB')} · teto ${kcal(plan.weekly_balance_cap_kcal, 'sem teto')}`,
    });
  }
  const politica = planPolicyLabel(plan);
  if (politica) linhas.push({ label: 'Política do ciclo', value: politica });
  linhas.push(
    { label: 'Fórmula da TMB', value: nutritionLabel(BMR_FORMULA_OPTIONS, plan.bmr_formula) ?? '-' },
    { label: 'Gasto do treino', value: nutritionLabel(TDEE_MODE_OPTIONS, plan.tdee_mode) ?? '-' },
    // #591: o NEAT não usa fator nem nível; mostra o kcal/passo (rótulo da API quando a tela o tem; senão o gravado).
    plan.tdee_mode === NEAT_TDEE_MODE
      ? {
          label: 'kcal por passo',
          value: neatLabel ?? (plan.kcal_per_step != null ? formatFixed(plan.kcal_per_step, KCAL_PER_STEP_DECIMALS) : 'Padrão (peso e altura)'),
        }
      : plan.tdee_mode === AUTO_TDEE_MODE
      ? {
          label: 'Rotina fora do exercício',
          value: rotuloFator ?? fatorInformado ?? nutritionLabel(ROUTINE_LEVEL_OPTIONS, plan.activity_level ?? DEFAULT_ROUTINE_LEVEL) ?? '-',
        }
      : {
          label: 'Nível de atividade',
          value: (plan.tdee_mode === ADAPTIVE_TDEE_MODE ? null : (rotuloFator ?? fatorInformado)) ?? nutritionLabel(ACTIVITY_LEVEL_OPTIONS, plan.activity_level) ?? 'O do perfil',
        },
    // Modo adaptativo: como o relógio informa as calorias e a versão do modelo gravada na publicação.
    ...(plan.tdee_mode === ADAPTIVE_TDEE_MODE
      ? [
          {
            label: 'Calorias do relógio',
            value: adaptiveLabel('calorie_mode', plan.energy_params?.watch_calorie_mode ?? DEFAULT_WATCH_CALORIE_MODE),
          },
          { label: 'Modelo energético', value: plan.energy_model_version ?? 'Definido ao publicar' },
          ...(energy
            ? [
                {
                  label: 'Confiança do gasto',
                  value: `${adaptiveLabel('confidence_level', energy.confidence_level)} (${fmtInt(energy.valid_days)} de ${fmtInt(energy.window_days)} dias válidos)`,
                },
              ]
            : []),
        ]
      : []),
    { label: 'Refeições por dia', value: plan.meals_per_day == null ? '-' : String(plan.meals_per_day) },
    { label: '% de gordura alvo', value: goalBodyFatText(plan, goal) },
    { label: 'Peso-alvo', value: plan.goal_weight_kg == null ? '-' : `${formatNumberOrDash(plan.goal_weight_kg, 1)} kg` },
  );

  return (
    <Card withBorder radius="md" bg="var(--mf-surface)">
      <Stack gap="xs">
        <Group justify="space-between" wrap="wrap">
          <Title order={4} c="var(--mf-ink)">
            {title}
          </Title>
          <Group gap="xs">
            <PlanStateBadge state={plan.state} />
            {plan.effective_from && (
              <Text size="xs" c="dimmed">
                Vale desde {formatDateBR(plan.effective_from)}
              </Text>
            )}
          </Group>
        </Group>
        <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs" verticalSpacing={4}>
          {linhas.map((linha) => (
            <div key={linha.label}>
              <Text size="xs" c="dimmed">
                {linha.label}
              </Text>
              <Text size="sm" c="var(--mf-ink)">
                {linha.value}
              </Text>
            </div>
          ))}
        </SimpleGrid>
        {plan.notes && (
          <Text size="sm" c="var(--mf-ink-2)">
            {plan.notes}
          </Text>
        )}
      </Stack>
    </Card>
  );
}
