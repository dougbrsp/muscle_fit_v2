'use client';

import { Button, Checkbox, Fieldset, Grid, Group, NumberInput, SegmentedControl, Select, Stack, Switch, Text, Textarea } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { useMutation, useQuery } from '@tanstack/react-query';
import { formatNumberOrDash } from '@/lib/format';
import { Children, useEffect, useRef, useState, type ReactNode } from 'react';
import { NutritionLimitations } from './NutritionLimitations';
import { TdeeBreakdownLines } from './TdeeBreakdown';
import motorConstants from '@/lib/motor-constants.generated.json';
import { PlanCycleDays, flatCycleDays, withoutDayWarnings, type CycleDaysValue } from './PlanCycleDays';
import { PlanSuggestionPanel } from './PlanSuggestionPanel';
import { previewPlanDraft } from '@/lib/nutrition-plan-suggestion';
import { createNutritionPlan, nutritionErrorInfo, planPreviewQuery, updateNutritionPlan } from '@/lib/nutrition-api';
import {
  ACTIVITY_LEVEL_OPTIONS,
  AUTO_TDEE_MODE,
  DEFAULT_ROUTINE_LEVEL,
  ROUTINE_LEVEL_OPTIONS,
  TDEE_MODE_HINTS,
  BMR_FORMULA_OPTIONS,
  BREAK_PROTOCOL_OPTIONS,
  WEEKDAY_OPTIONS,
  CALORIE_BALANCE_RANGES,
  CALORIE_BALANCE_STRATEGIES,
  calorieBalanceDirection,
  calorieBalanceFatWarningRange,
  calorieBalanceLabel,
  calorieBalanceShareMax,
  DEFAULT_DAY_KIND,
  DEFAULT_BMR_FORMULA,
  DEFAULT_MACRO_PRIORITY,
  DEFAULT_MANUAL_TRAINING_MODE,
  MANUAL_TRAINING_MODES_BY_TDEE_MODE,
  NEAT_DEFAULT_COEFFICIENT,
  NEAT_TDEE_MODE,
  MANUAL_TRAINING_MODE_HINTS,
  MANUAL_TRAINING_MODE_OPTIONS,
  DEFAULT_TDEE_MODE,
  DEFAULT_CARB_CYCLE_POLICY,
  MACRO_PRIORITY_OPTIONS,
  NUTRITION_FORM_RANGES,
  PROTEIN_BASIS_OPTIONS,
  SEX_OPTIONS,
  STRATEGY_OPTIONS,
  TDEE_MODE_OPTIONS,
  WATCH_CALORIE_MODE_OPTIONS,
  WEEKLY_BALANCE_CAP_RANGE,
  WEEKLY_BALANCE_FLOOR_RANGE,
  fieldAppliesToStrategy,
  nutritionLabel,
  strategyFormRanges,
  type NutritionCode,
  type StrategyFormRanges,
} from '@/lib/nutrition-constants';
import { cyclePolicyPayload, initialCyclePolicy } from '@/lib/nutrition-cycle-policy';
import { asField, formatKcal, inputNumberOrNull, percentToShare, shareToPercent } from '@/lib/nutrition-format';
import {
  balanceFormFields,
  balanceShareToPercent,
  cycleDaysPayload,
  breakRefeedPayload,
  DEFAULT_BREAK_PROTOCOL,
  MAX_REFEED_WEEKDAYS,
  toggleRefeedDay,
  fieldErrorText,
  ACTIVITY_FACTOR_DECIMALS,
  ACTIVITY_FACTOR_MAX,
  ACTIVITY_FACTOR_MIN,
  ACTIVITY_FACTOR_STEP,
  activityFactorClientError,
  activityFactorFormFields,
  activityFactorPayload,
  activityFactorServerError,
  fieldServerError,
  KCAL_PER_STEP_DECIMALS,
  KCAL_PER_STEP_MAX,
  KCAL_PER_STEP_MIN,
  KCAL_PER_STEP_STEP,
  kcalPerStepClientError,
  kcalPerStepPayload,
  weeklyBalanceApplies,
  weeklyBalanceFormFields,
  weeklyBalancePayload,
  WEEKLY_BALANCE_CAP_BELOW_FLOOR_CODE,
  neatAvg7Text,
  neatStepsMissing,
  NEAT_STEPS_SOURCE_HINT,
  type ActivityFactorUnit,
  withCalorieBalance,
  withFatGPerKg,
  fatFormFields,
  fatGPerKgWarningRange,
  FAT_G_PER_KG_DECIMALS,
  FAT_G_PER_KG_LABELS,
  macroPriorityPayload,
  manualTargetsPayload,
  maintenanceAdjustPayload,
  manualTrainingModePayload,
} from '@/lib/nutrition-plan-form';
import {
  applySuggestion,
  keepSuggestion,
  suggestionCurrentPayload,
  undoSuggestion,
  type PlanSuggestionFields,
  type SuggestionFormSlice,
} from '@/lib/nutrition-plan-suggestion';
import { ADAPTIVE_TDEE_MODE, DEFAULT_WATCH_CALORIE_MODE, adaptiveFieldHint } from '@/lib/nutrition-dashboard';
import {
  type NutritionPlan,
  type NutritionPlanSaved,
  type NutritionPlanSettingsPayload,
  type NutritionWatchCalorieMode,
} from '@/lib/nutrition-types';

/** Ajuda (`description`) abaixo do campo: o rótulo e o campo da linha ficam alinhados por cima, seja qual for a altura da ajuda. */
const AJUDA_ABAIXO = { inputWrapperOrder: ['label', 'input', 'error', 'description'] as ('label' | 'input' | 'error' | 'description')[] };

/** Linha da grade única: 1 filho = largura inteira, 2 = metades, 3+ = terços; uma coluna no estreito. Sem metades vazias. */
export function Linha({ children }: { children: ReactNode }) {
  const itens = Children.toArray(children);
  if (itens.length === 0) return null;
  const span = itens.length === 1 ? 12 : itens.length === 2 ? 6 : 4;
  return (
    <Grid gutter="md" align="flex-start">
      {itens.map((item, i) => (
        <Grid.Col key={i} span={{ base: 12, sm: span }}>
          {item}
        </Grid.Col>
      ))}
    </Grid>
  );
}

/** Seção condicional: abre logo abaixo do controle e rola (suave) só o necessário até o primeiro campo novo; ao fechar não rola. */
function Revelar({ aberto, children }: { aberto: boolean; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const antes = useRef(aberto);
  useEffect(() => {
    if (aberto && !antes.current) {
      const alvo = ref.current?.querySelector<HTMLElement>('input:not([type=radio]):not([type=hidden]), select, textarea, button') ?? ref.current;
      const reduzir = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      alvo?.scrollIntoView({ block: 'nearest', behavior: reduzir ? 'auto' : 'smooth' });
    }
    antes.current = aberto;
  }, [aberto]);
  return aberto ? <div ref={ref}>{children}</div> : null;
}

type NumberField = number | string;


type FormState = {
  strategy: NutritionCode | null;
  advanced: boolean;
  protein: NumberField;
  fatPercent: NumberField;
  /** Unidade da gordura (#450): % das kcal (padrão) ou g/kg; o valor de cada uma fica guardado ao alternar. */
  fatUnit: 'percent' | 'gkg';
  fatGPerKg: NumberField;
  ratePercent: NumberField;
  surplusPercent: NumberField;
  carbMin: NumberField;
  bmrFormula: NutritionCode;
  tdeeMode: NutritionCode;
  watchCalorieMode: NutritionWatchCalorieMode;
  activityLevel: NutritionCode | null;
  /** Fator de atividade (#587): pela escala de nível ou pelo número; o valor digitado fica guardado ao alternar. */
  activityFactorUnit: ActivityFactorUnit;
  activityFactor: NumberField;
  /** kcal por passo do NEAT (#591); vazio = padrão do motor. Fica guardado ao trocar de modo. */
  kcalPerStep: NumberField;
  /** Equilíbrio semanal (#598); piso/teto vazios = TMB / sem teto. Ficam guardados ao alternar a chave. */
  weeklyBalance: boolean;
  weeklyFloor: NumberField;
  weeklyCap: NumberField;
  meals: NumberField;
  goalBodyFat: NumberField;
  goalWeight: NumberField;
  macroPriority: NutritionCode;
  manualOn: boolean;
  manualMode: NutritionCode;
  manualProtein: NumberField;
  manualCarb: NumberField;
  manualFat: NumberField;
  /** Ajuste calórico percentual (#372): exclusivo com as gramas manuais; o % é o digitado (fração só no corpo). */
  balanceOn: boolean;
  /** Cutting: a pessoa já escolheu percentual ou ritmo? Plano novo começa sem escolha; edição já tem o modo salvo. */
  deficitChosen: boolean;
  balancePercent: NumberField;
  balanceFat: NumberField;
  cycleOn: boolean;
  cycleDays: CycleDaysValue;
  cyclePolicy: NutritionCode;
  breakProtocol: NutritionCode;
  refeedDays: number[];
  notes: string;
};

/** Protocolo de diet break e dias de refeed (cutting). Opções, rótulos e limite vêm do motor; o backend valida. */
function PlanBreakRefeed({ protocol, onProtocolChange, days, onDaysChange }: {
  protocol: NutritionCode;
  onProtocolChange: (value: NutritionCode) => void;
  days: number[];
  onDaysChange: (value: number[]) => void;
}) {
  const [exceeded, setExceeded] = useState(false);
  return (
    <Stack gap="xs" data-testid="plan-break-refeed">
      <Select
        label="Protocolo de pausa de dieta"
        allowDeselect={false}
        data={BREAK_PROTOCOL_OPTIONS.map((o) => ({ value: o.value, label: o.label }))}
        value={protocol}
        onChange={(value) => value && onProtocolChange(value)}
      />
      <Checkbox.Group
        label="Dias de refeed na semana"
        description={`Até ${MAX_REFEED_WEEKDAYS} dia(s) por semana.`}
        error={exceeded ? `Escolha no máximo ${MAX_REFEED_WEEKDAYS} dia(s) de refeed.` : undefined}
        value={days.map(String)}
        onChange={() => {}}
      >
        <Group gap="md" mt={4}>
          {WEEKDAY_OPTIONS.map((o) => (
            <Checkbox
              key={o.value}
              value={o.value}
              label={o.label}
              checked={days.includes(Number(o.value))}
              onChange={() => {
                const next = toggleRefeedDay(days, Number(o.value), MAX_REFEED_WEEKDAYS);
                setExceeded(next.exceeded);
                onDaysChange(next.days);
              }}
            />
          ))}
        </Group>
      </Checkbox.Group>
    </Stack>
  );
}

const SALVE_PARA_VER = 'Salve para ver as % atualizadas';
/** Espera da digitação antes de pedir a prévia do fator (interface, não regra). */
const ATRASO_DA_PREVIA_FATOR_MS = 500;

/** Tipo "normal" do dia (código do motor em `DAY_KIND_OPTIONS`). */
const NORMAL_DAY_KIND: NutritionCode = DEFAULT_DAY_KIND;

/** Defaults da estratégia exatamente como o motor exporta (`form_ranges`). */
function strategyDefaults(ranges: StrategyFormRanges | null, advanced: boolean): Partial<FormState> {
  if (!ranges) return {};
  const superavit = advanced ? ranges.surplus_share_default_advanced : ranges.surplus_share_default;
  return {
    protein: asField(ranges.protein_g_per_kg_default),
    fatPercent: asField(shareToPercent(ranges.fat_kcal_share_default)),
    ratePercent: asField(shareToPercent(ranges.weekly_rate_share_default ?? null)),
    surplusPercent: asField(shareToPercent(superavit ?? null)),
    carbMin: asField(ranges.carb_min_g_per_kg_default ?? null),
  };
}

export function initialState(plan: NutritionPlan | null): FormState {
  if (plan) {
    return {
      strategy: plan.strategy,
      advanced: plan.advanced,
      protein: asField(plan.protein_g_per_kg),
      fatPercent: asField(shareToPercent(plan.fat_kcal_share)),
      ...fatFormFields(plan.fat_g_per_kg),
      ratePercent: asField(shareToPercent(plan.weekly_rate_share)),
      surplusPercent: asField(shareToPercent(plan.surplus_share)),
      carbMin: asField(plan.carb_min_g_per_kg),
      bmrFormula: plan.bmr_formula,
      tdeeMode: plan.tdee_mode,
      watchCalorieMode: plan.energy_params?.watch_calorie_mode ?? DEFAULT_WATCH_CALORIE_MODE,
      activityLevel: plan.activity_level,
      ...activityFactorFormFields(plan.activity_factor),
      kcalPerStep: asField(plan.kcal_per_step),
      ...weeklyBalanceFormFields(plan),
      meals: asField(plan.meals_per_day),
      goalBodyFat: asField(plan.goal_body_fat_percent),
      goalWeight: asField(plan.goal_weight_kg),
      macroPriority: plan.macro_priority ?? DEFAULT_MACRO_PRIORITY,
      manualOn: plan.manual_targets != null,
      manualMode: plan.manual_targets?.training_mode ?? DEFAULT_MANUAL_TRAINING_MODE,
      manualProtein: asField(plan.manual_targets?.protein_g),
      manualCarb: asField(plan.manual_targets?.carb_g),
      manualFat: asField(plan.manual_targets?.fat_g),
      ...balanceFormFields(plan.calorie_balance),
      deficitChosen: true,
      cycleOn: plan.cycle_days != null,
      cycleDays: { ...flatCycleDays(NORMAL_DAY_KIND), ...(plan.cycle_days ?? {}) },
      cyclePolicy: initialCyclePolicy(plan.carb_cycle_policy),
      breakProtocol: plan.break_protocol ?? DEFAULT_BREAK_PROTOCOL,
      refeedDays: [...(plan.refeed_weekdays ?? [])],
      notes: plan.notes ?? '',
    };
  }
  return {
    strategy: null,
    advanced: false,
    protein: '',
    fatPercent: '',
    ...fatFormFields(null),
    ratePercent: '',
    surplusPercent: '',
    carbMin: '',
    bmrFormula: DEFAULT_BMR_FORMULA,
    tdeeMode: DEFAULT_TDEE_MODE,
    watchCalorieMode: DEFAULT_WATCH_CALORIE_MODE,
    activityLevel: null,
    ...activityFactorFormFields(null),
    kcalPerStep: '',
    ...weeklyBalanceFormFields(null),
    meals: '',
    goalBodyFat: '',
    goalWeight: '',
    macroPriority: DEFAULT_MACRO_PRIORITY,
    manualOn: false,
    manualMode: DEFAULT_MANUAL_TRAINING_MODE,
    manualProtein: '',
    manualCarb: '',
    manualFat: '',
    ...balanceFormFields(null),
    deficitChosen: false,
    cycleOn: false,
    cycleDays: flatCycleDays(NORMAL_DAY_KIND),
    cyclePolicy: DEFAULT_CARB_CYCLE_POLICY,
    breakProtocol: DEFAULT_BREAK_PROTOCOL,
    refeedDays: [],
    notes: '',
  };
}

/** Limites do campo em % a partir da faixa em fração do motor. */
/** Rótulo do aviso "gramas manuais ignoram a compensação" vindo da prévia (aviso geral ou de algum dia), se houver. */
function ignoredManualLabel(preview: { warnings: { code: string; label: string }[]; week: { limitations: { code: string; label: string }[] }[] } | undefined): string | null {
  const code = motorConstants.nutrition.fat_compensation_ignored_manual;
  const itens = [...(preview?.warnings ?? []), ...(preview?.week.flatMap((dia) => dia.limitations) ?? [])];
  return itens.find((item) => item.code === code)?.label ?? null;
}

function percentBounds(faixa: ReadonlyArray<number> | undefined): { min?: number; max?: number } {
  if (!faixa) return {};
  return { min: shareToPercent(faixa[0]) ?? undefined, max: shareToPercent(faixa[1]) ?? undefined };
}

function bounds(faixa: ReadonlyArray<number> | undefined): { min?: number; max?: number } {
  return faixa ? { min: faixa[0], max: faixa[1] } : {};
}

function rangeHint(faixa: ReadonlyArray<number> | undefined, suffix: string, asPercent = false): string | undefined {
  if (!faixa) return undefined;
  const limites = asPercent ? percentBounds(faixa) : bounds(faixa);
  return `Faixa da fonte: ${limites.min?.toLocaleString('pt-BR')}–${limites.max?.toLocaleString('pt-BR')}${suffix}`;
}

function stopBodyFatHint(strategy: NutritionCode | null): string | undefined {
  const tabela = (NUTRITION_FORM_RANGES.stop_body_fat_percent as Record<string, Record<string, number> | undefined>)[
    strategy ?? ''
  ];
  if (!tabela) return 'Vazio: sem meta de % de gordura.';
  const partes = Object.entries(tabela).map(([sexo, valor]) => `${nutritionLabel(SEX_OPTIONS, sexo)} ${valor}%`);
  return `Vazio: padrão do motor (${partes.join(' / ')}).`;
}

type Props = {
  /** Dono do plano (admin/PT); `null` = o próprio usuário (D2). */
  userId: number | null;
  plan: NutritionPlan | null;
  /** Ajuste da manutenção do plano em vigor: um rascunho NOVO de manutenção o herda (o check-in o moveu). */
  inheritedMaintenanceAdjust?: number | null;
  onSaved: (plan: NutritionPlanSaved) => void;
  onCancel: () => void;
};

/**
 * Formulário do rascunho (o próprio usuário, ou admin/PT para outro usuário). Opções, faixas e defaults vêm do motor
 * (`motor-constants.generated.json` via `nutrition-constants.ts`); a API valida
 * de novo e responde 400 com o código do motor. Frações (gordura, ritmo,
 * superávit) aparecem em % só para a tela.
 */
export function PlanForm({ userId, plan, inheritedMaintenanceAdjust = null, onSaved, onCancel }: Props) {
  const [form, setForm] = useState<FormState>(() => initialState(plan));
  // Os campos que a sugestão da IA preencheu, como estavam, para o "Desfazer".
  const [antesDaSugestao, setAntesDaSugestao] = useState<SuggestionFormSlice | null>(null);
  const [sugestaoPendente, setSugestaoPendente] = useState(false);
  const ranges = strategyFormRanges(form.strategy);
  const surplusRange = form.advanced ? ranges?.surplus_share_advanced : ranges?.surplus_share;
  // Quais campos a estratégia usa: `STRATEGY_ONLY_FIELDS` do motor (via JSON gerado).
  const usaRitmo = fieldAppliesToStrategy('weekly_rate_share', form.strategy);
  const ehCutting = form.strategy === 'cutting'; // refeed/diet break: o backend só aplica no cutting
  const usaSuperavit = fieldAppliesToStrategy('surplus_share', form.strategy);
  const usaCarboMinimo = fieldAppliesToStrategy('carb_min_g_per_kg', form.strategy);
  const usaAjusteManutencao = fieldAppliesToStrategy('maintenance_kcal_adjust', form.strategy);
  const ajusteManutencao = maintenanceAdjustPayload(usaAjusteManutencao, plan, inheritedMaintenanceAdjust);

  // Modos das gramas manuais que valem para o gasto do treino escolhido (`add_training` só com o treino à parte).
  const automatico = form.tdeeMode === AUTO_TDEE_MODE;
  const adaptativo = form.tdeeMode === ADAPTIVE_TDEE_MODE;
  const neat = form.tdeeMode === NEAT_TDEE_MODE; // #591: TMB + passos × kcal/passo + treino, sem fator de atividade
  const modosManuais = MANUAL_TRAINING_MODES_BY_TDEE_MODE[form.tdeeMode] ?? [DEFAULT_MANUAL_TRAINING_MODE];

  // Ajuste percentual: só vale nas estratégias com teto no motor (`share_max`); na manutenção fica indisponível.
  const balanceMax = calorieBalanceShareMax(form.strategy);
  const balanceMaxPercent = balanceShareToPercent(balanceMax);
  // Cutting sem escolha (plano novo): nenhum modo vale e o envio fica bloqueado.
  const precisaEscolher = usaRitmo && !form.deficitChosen;
  const balanceOn = form.balanceOn && balanceMax != null && !precisaEscolher;
  const direcao = calorieBalanceDirection(form.strategy);
  // Gordura em g/kg (#450): vale em todos os modos com o campo de gordura; manual e ajuste percentual têm a sua.
  const fatGkgOn = form.fatUnit === 'gkg' && !form.manualOn && !balanceOn && !precisaEscolher;
  // g/kg sem valor: o backend recusa null; bloqueia o Salvar e mostra o erro no campo.
  const gkgVazio = fatGkgOn && form.fatGPerKg === '';
  // Fator de atividade como número (#587): fora do adaptativo (que não usa fator × TMB). Inválido bloqueia o Salvar.
  const fatorNumero = !adaptativo && !neat && form.activityFactorUnit === 'number';
  const erroFatorCliente = fatorNumero ? activityFactorClientError(form.activityFactor) : undefined;
  // kcal por passo (#591): vazio vale (padrão do motor); fora da faixa do espelho bloqueia o Salvar.
  const erroCoefCliente = neat ? kcalPerStepClientError(form.kcalPerStep) : undefined;

  // Prévia do rascunho salvo (mesma chave da prévia da tela): kcal e % por macro vêm da API, sem conta aqui.
  const previewQuery = useQuery({ ...planPreviewQuery(plan ?? { id: 0, updated_at: null, state: '' }), enabled: plan != null && (form.manualOn || form.cycleOn || balanceOn || fatGkgOn) });
  const preview = previewQuery.data;
  // A prévia é do rascunho SALVO: com edição não salva, os números dela não valem para o que está na tela.
  const semSalvar = plan != null && JSON.stringify(form) !== JSON.stringify(initialState(plan));
  const shares = preview?.target.macro_kcal_shares;
  const shareText = (share: number | undefined) => {
    if (semSalvar && preview) return SALVE_PARA_VER;
    const pct = shareToPercent(share);
    return pct == null ? undefined : `${formatNumberOrDash(pct, 0)}% das kcal`;
  };

  function update(patch: Partial<FormState>) {
    if ('activityFactor' in patch || 'activityFactorUnit' in patch || 'kcalPerStep' in patch || 'weeklyFloor' in patch || 'weeklyCap' in patch) saveMutation.reset(); // limpa o 422 antigo
    setForm((atual) => ({ ...atual, ...patch }));
  }

  function changeStrategy(strategy: NutritionCode | null) {
    update({ strategy, advanced: false, // Em edição só pede nova escolha ao vir de uma estratégia sem ritmo (bulking/manutenção).
      ...(plan && usaRitmo ? {} : { deficitChosen: false }), ...strategyDefaults(strategyFormRanges(strategy), false) });
  }

  function changeAdvanced(advanced: boolean) {
    const superavit = advanced ? ranges?.surplus_share_default_advanced : ranges?.surplus_share_default;
    update({ advanced, surplusPercent: asField(shareToPercent(superavit ?? null)) });
  }

  const payload: NutritionPlanSettingsPayload = withCalorieBalance(withFatGPerKg({
    strategy: form.strategy ?? '',
    advanced: usaSuperavit ? form.advanced : false,
    // Com gramas manuais os campos só ficam ocultos: o rascunho mantém os valores (o motor os ignora nas gramas).
    protein_g_per_kg: inputNumberOrNull(form.protein),
    fat_kcal_share: percentToShare(form.fatPercent),
    weekly_rate_share: usaRitmo ? percentToShare(form.ratePercent) : null,
    surplus_share: usaSuperavit ? percentToShare(form.surplusPercent) : null,
    // Com a gordura em g/kg o motor recusa o carbo mínimo (`fat_g_per_kg_replaces_field:carb_min_g_per_kg`): vai null.
    carb_min_g_per_kg: usaCarboMinimo && !fatGkgOn ? inputNumberOrNull(form.carbMin) : null,
    bmr_formula: form.bmrFormula,
    tdee_mode: form.tdeeMode,
    activity_level: automatico ? (form.activityLevel ?? DEFAULT_ROUTINE_LEVEL) : form.activityLevel,
    // O NEAT recusa o fator (`param_not_applicable:activity_factor`): vai null.
    activity_factor: activityFactorPayload(!adaptativo && !neat, form.activityFactorUnit, form.activityFactor),
    // Só o NEAT envia `kcal_per_step` (null = padrão): o payload dos outros modos não muda e a API zera ao sair do NEAT.
    ...(neat ? { kcal_per_step: kcalPerStepPayload(true, form.kcalPerStep) } : {}),
    ...weeklyBalancePayload(form.tdeeMode, form.weeklyBalance, form.weeklyFloor, form.weeklyCap),
    meals_per_day: inputNumberOrNull(form.meals),
    goal_body_fat_percent: inputNumberOrNull(form.goalBodyFat),
    goal_weight_kg: inputNumberOrNull(form.goalWeight),
    macro_priority: macroPriorityPayload(form.manualOn, form.macroPriority),
    manual_targets: manualTargetsPayload(form.manualOn, form.manualProtein, form.manualCarb, form.manualFat),
    manual_training_mode: manualTrainingModePayload(
      form.manualOn,
      modosManuais.includes(form.manualMode) ? form.manualMode : DEFAULT_MANUAL_TRAINING_MODE,
    ),
    cycle_days: cycleDaysPayload(form.cycleOn, form.cycleDays),
    carb_cycle_policy: cyclePolicyPayload(form.cyclePolicy),
    ...(ehCutting ? breakRefeedPayload(form.breakProtocol, form.refeedDays) : {}),
    maintenance_kcal_adjust: ajusteManutencao,
    // Só o modo adaptativo envia `energy_params`: o payload dos planos legados não muda.
    ...(adaptativo ? { energy_params: { watch_calorie_mode: form.watchCalorieMode } } : {}),
    notes: form.notes.trim() ? form.notes.trim() : null,
  }, fatGkgOn, form.fatGPerKg), balanceOn, form.balancePercent, form.balanceFat);

  function setSuggestionState(state: { form: FormState; undo: SuggestionFormSlice | null }) {
    setForm(state.form);
    setAntesDaSugestao(state.undo);
  }

  const formRef = useRef<HTMLFieldSetElement>(null);
  // Bloqueios de validação do cliente (a mensagem de cada campo já aparece junto dele).
  const bloqueado = erroFatorCliente != null || erroCoefCliente != null || precisaEscolher || gkgVazio;

  /** Rola até o primeiro campo marcado como inválido (aria-invalid, na ordem da tela) e põe o foco nele. */
  function irAoPrimeiroInvalido(): boolean {
    const alvo = formRef.current?.querySelector<HTMLElement>('[aria-invalid="true"]');
    if (!alvo) return false;
    const reduzir = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    alvo.scrollIntoView({ block: 'center', behavior: reduzir ? 'auto' : 'smooth' });
    alvo.focus({ preventScroll: true });
    return true;
  }

  function salvar() {
    if (bloqueado) {
      irAoPrimeiroInvalido();
      return;
    }
    saveMutation.mutate();
  }

  const saveMutation = useMutation({
    mutationFn: () => {
      return plan
        ? updateNutritionPlan(plan.id, payload)
        : createNutritionPlan(userId == null ? payload : { ...payload, user_id: userId });
    },
    onSuccess: onSaved,
  });

  // Erro da API por campo: o campo recebe a mensagem e o foco.
  useEffect(() => {
    if (saveMutation.isError) irAoPrimeiroInvalido();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saveMutation.error]);

  const erro = saveMutation.isError ? nutritionErrorInfo(saveMutation.error, 'Não foi possível salvar o rascunho.') : null;
  // Erros do salvar e bloqueios da prévia do rascunho salvo que apontam um campo (`<código>:<campo>`).
  const itensDeCampo = [...(erro?.items ?? []), ...((balanceOn || fatGkgOn) && preview && !semSalvar ? (preview.blocking ?? []) : [])];
  const erroDoCampo = (campo: string) => fieldErrorText(itensDeCampo, campo);
  const erroFator = erroFatorCliente ?? (saveMutation.isError ? activityFactorServerError(saveMutation.error) : undefined) ?? erroDoCampo('activity_factor');
  const erroPiso = saveMutation.isError ? erroDoCampo('weekly_balance_floor_kcal') : undefined;
  const erroTeto = saveMutation.isError
    ? (erroDoCampo('weekly_balance_cap_kcal') ?? itensDeCampo.find((i) => i.code === WEEKLY_BALANCE_CAP_BELOW_FLOOR_CODE)?.label)
    : undefined;
  const erroCoef = erroCoefCliente ?? (saveMutation.isError ? fieldServerError(saveMutation.error, 'kcal_per_step') : undefined) ?? erroDoCampo('kcal_per_step');

  // Base TMB × fator e rótulo do formulário COMO ESTÁ: prévia do motor sem gravar (`POST /nutrition/plan-preview`).
  const [corpoDoFator] = useDebouncedValue(
    ((fatorNumero && !erroFatorCliente) || (neat && !erroCoefCliente)) && form.strategy && !precisaEscolher && !gkgVazio
      ? JSON.stringify(userId == null ? payload : { ...payload, user_id: userId })
      : null,
    ATRASO_DA_PREVIA_FATOR_MS,
  );
  const previaFator = useQuery({
    queryKey: ['nutrition-plan-draft-preview', 'activity-factor', corpoDoFator] as const,
    queryFn: () => previewPlanDraft(JSON.parse(corpoDoFator as string)),
    enabled: corpoDoFator !== null,
    retry: false,
  });
  const tdeeFator = previaFator.data?.target.tdee;
  const neatSemPassos = neat ? neatStepsMissing(previaFator.data) : null;
  const neatMedia = neat ? neatAvg7Text(tdeeFator?.neat) : null;
  const alvoPrevia = previaFator.data?.target;
  const proteinBasis = nutritionLabel(PROTEIN_BASIS_OPTIONS, ranges?.protein_basis);

  return (
    <Stack gap="md">
      <PlanSuggestionPanel
        userId={userId}
        current={suggestionCurrentPayload(payload, form.manualOn)}
        draft={form.strategy ? (userId == null ? payload : { ...payload, user_id: userId }) : null}
        onApply={(fields: PlanSuggestionFields) => setSuggestionState(applySuggestion({ form, undo: antesDaSugestao }, fields))}
        onUndo={() => setSuggestionState(undoSuggestion({ form, undo: antesDaSugestao }))}
        onKeep={() => setSuggestionState(keepSuggestion({ form, undo: antesDaSugestao }))}
        onPendingChange={setSugestaoPendente}
        unavailableReason={
          balanceOn ? 'A sugestão por IA não conhece o ajuste calórico percentual: desligue o modo para pedir uma sugestão.' : null
        }
      />

      <Fieldset ref={formRef} variant="unstyled" p={0} disabled={sugestaoPendente}>
        <Stack gap="md">
          <Linha>
            <Select
              label="Estratégia"
              placeholder="Escolha a estratégia"
              data={[...STRATEGY_OPTIONS]}
              value={form.strategy}
              onChange={changeStrategy}
              required
              allowDeselect={false}
            />
            {ranges && usaSuperavit && !balanceOn && (
              <Switch
                mt="xl"
                label="Nível avançado (superávit menor)"
                checked={form.advanced}
                onChange={(event) => changeAdvanced(event.currentTarget.checked)}
              />
            )}
          </Linha>

          <Linha>
            <NumberInput
              label="Peso-alvo (kg)"
              value={form.goalWeight}
              onChange={(goalWeight) => update({ goalWeight })}
              {...bounds(NUTRITION_FORM_RANGES.weight_kg)}
              decimalScale={1}
              decimalSeparator=","
            />
            <NumberInput
              label="% de gordura alvo"
              {...AJUDA_ABAIXO}
              description={stopBodyFatHint(form.strategy)}
              value={form.goalBodyFat}
              onChange={(goalBodyFat) => update({ goalBodyFat })}
              {...bounds(NUTRITION_FORM_RANGES.body_fat_percent)}
              decimalScale={1}
              decimalSeparator=","
              suffix="%"
            />
          </Linha>

          {!adaptativo && !neat && (
            <Stack gap={4} data-testid="fator-atividade">
              <Linha>
                <Select
                  label="Fator de atividade"
                  data={[
                    { value: 'level', label: 'Escala de nível' },
                    { value: 'number', label: 'Número' },
                  ]}
                  value={form.activityFactorUnit}
                  onChange={(unit) => update({ activityFactorUnit: unit === 'number' ? 'number' : 'level' })}
                  allowDeselect={false}
                  data-testid="fator-modo"
                />
                {fatorNumero && (
                  <NumberInput
                    label="Fator (número)"
                    {...AJUDA_ABAIXO}
                    description={
                      automatico
                        ? 'Vale para a rotina fora do exercício nos dias sincronizados; sem sincronização vale o fator da escala.'
                        : 'Substitui o fator da escala de nível na conta do gasto.'
                    }
                    value={form.activityFactor}
                    onChange={(activityFactor) => update({ activityFactor })}
                    min={ACTIVITY_FACTOR_MIN}
                    max={ACTIVITY_FACTOR_MAX}
                    step={ACTIVITY_FACTOR_STEP}
                    decimalScale={ACTIVITY_FACTOR_DECIMALS}
                    decimalSeparator=","
                    allowNegative={false}
                    clampBehavior="none"
                    error={erroFator}
                    data-testid="fator-numero"
                  />
                )}
              </Linha>
                {fatorNumero && corpoDoFator !== null && (
                  <Text size="xs" c="var(--mf-ink-2)" aria-live="polite" data-testid="fator-base">
                    {previaFator.isError
                      ? nutritionErrorInfo(previaFator.error, 'Não foi possível calcular a base agora.').message
                      : tdeeFator?.base_kcal != null
                        ? `Base (TMB × fator): ${formatKcal(tdeeFator.base_kcal)}${tdeeFator.activity_factor_label ? ` · ${tdeeFator.activity_factor_label}` : ''}`
                        : previaFator.isFetching
                          ? 'Calculando a base…'
                          : 'Base indisponível: faltam dados do perfil (TMB).'}
                  </Text>
                )}
            </Stack>
          )}

          <Linha>
            <Select
              label="Fórmula da TMB"
              {...AJUDA_ABAIXO}
              description={adaptativo ? adaptiveFieldHint('bmr_formula') : undefined}
              data={[...BMR_FORMULA_OPTIONS]}
              value={form.bmrFormula}
              onChange={(bmrFormula) => update({ bmrFormula: bmrFormula ?? DEFAULT_BMR_FORMULA })}
              allowDeselect={false}
            />
            <Select
              label="Gasto do treino"
              {...AJUDA_ABAIXO}
              description={TDEE_MODE_HINTS[form.tdeeMode]}
              data={[...TDEE_MODE_OPTIONS]}
              value={form.tdeeMode}
              onChange={(tdeeMode) => {
                const novo = tdeeMode ?? DEFAULT_TDEE_MODE;
                // O nível guardado muda de sentido entre o automático (rotina) e os outros (nível de atividade): recomeça.
                update({ tdeeMode: novo, activityLevel: (novo === AUTO_TDEE_MODE) === automatico ? form.activityLevel : null });
              }}
              allowDeselect={false}
            />
            {!automatico && !neat && ( // #591: o NEAT não usa a escala do fator; o valor fica no estado e no corpo
              <Select
                label="Nível de atividade"
                {...AJUDA_ABAIXO}
                description={
                  adaptativo
                    ? adaptiveFieldHint('activity_level')
                    : 'Usado na conta do gasto do dia (o fator já considera se o exercício está incluído).'
                }
                placeholder="Usar o do perfil"
                data={[...ACTIVITY_LEVEL_OPTIONS]}
                value={form.activityLevel}
                onChange={(activityLevel) => update({ activityLevel })}
                disabled={fatorNumero}
                clearable
              />
            )}
          </Linha>

          {automatico && (
            <Linha>
              <Select
                label="Rotina fora do exercício"
                {...AJUDA_ABAIXO}
                description="Como é o seu dia sem contar o treino. O treino e o cardio medidos pelo Intervals entram à parte."
                data={[...ROUTINE_LEVEL_OPTIONS]}
                value={form.activityLevel ?? DEFAULT_ROUTINE_LEVEL}
                onChange={(activityLevel) => update({ activityLevel: activityLevel ?? DEFAULT_ROUTINE_LEVEL })}
                allowDeselect={false}
              />
            </Linha>
          )}

          {neat && (
            <Linha>
            <Stack gap={4} data-testid="neat-passos">
                <NumberInput
                  label="kcal por passo"
                  {...AJUDA_ABAIXO}
                  description={`Vazio usa o padrão do motor: ${NEAT_DEFAULT_COEFFICIENT.kcal_per_kg_per_km.toLocaleString('pt-BR')} kcal/kg/km × peso × passada (${NEAT_DEFAULT_COEFFICIENT.stride_height_ratio.toLocaleString('pt-BR')} × altura). Líquido, acima do repouso.`}
                  placeholder="Padrão (peso e altura)"
                  value={form.kcalPerStep}
                  onChange={(kcalPerStep) => update({ kcalPerStep })}
                  min={KCAL_PER_STEP_MIN}
                  max={KCAL_PER_STEP_MAX}
                  step={KCAL_PER_STEP_STEP}
                  decimalScale={KCAL_PER_STEP_DECIMALS}
                  decimalSeparator=","
                  allowNegative={false}
                  clampBehavior="none"
                  error={erroCoef}
                  data-testid="neat-coeficiente"
                />
                <Button
                  variant="subtle"
                  size="compact-sm"
                  style={{ alignSelf: 'flex-start' }}
                  onClick={() => update({ kcalPerStep: '' })}
                  disabled={form.kcalPerStep === ''}
                  data-testid="neat-coeficiente-padrao"
                >
                  Voltar ao padrão
                </Button>
                {corpoDoFator !== null && (
                  <Stack gap={4} aria-live="polite" data-testid="neat-composicao">
                    {previaFator.isError ? (
                      <Text size="xs" c="var(--mf-ink-2)">
                        {nutritionErrorInfo(previaFator.error, 'Não foi possível calcular o NEAT agora.').message}
                      </Text>
                    ) : tdeeFator?.neat_label || neatSemPassos ? (
                      <>
                        {neatSemPassos && (
                          <Text size="xs" c="var(--mf-ink-2)" data-testid="neat-sem-passos">
                            {neatSemPassos.label} {NEAT_STEPS_SOURCE_HINT}
                          </Text>
                        )}
                        {tdeeFator?.neat_label && (
                          <Text size="xs" c="var(--mf-ink-2)" data-testid="neat-rotulo">
                            {tdeeFator.neat_label}
                          </Text>
                        )}
                        {neatMedia && (
                          <Text size="xs" c="var(--mf-ink-2)" data-testid="neat-media">
                            {neatMedia}
                          </Text>
                        )}
                        {!neatSemPassos && alvoPrevia?.tdee_breakdown && <TdeeBreakdownLines breakdown={alvoPrevia.tdee_breakdown} />}
                        {!neatSemPassos && (
                          <Text size="xs" c="var(--mf-ink-2)" data-testid="neat-alvo">
                            {`Alvo: ${formatKcal(alvoPrevia?.kcal)}${alvoPrevia?.kcal_delta == null ? '' : ` (ajuste ${alvoPrevia.kcal_delta > 0 ? '+' : ''}${formatNumberOrDash(alvoPrevia.kcal_delta, 0)} kcal)`}`}
                          </Text>
                        )}
                      </>
                    ) : previaFator.isFetching ? (
                      <Text size="xs" c="var(--mf-ink-2)">Calculando o NEAT…</Text>
                    ) : (
                      <Text size="xs" c="var(--mf-ink-2)">NEAT indisponível: faltam dados do perfil (TMB, peso ou altura).</Text>
                    )}
                  </Stack>
                )}
              </Stack>
            </Linha>
          )}

          {adaptativo && (
            <Linha>
            <Select
                label="Calorias do relógio"
                {...AJUDA_ABAIXO}
                description={adaptiveFieldHint('watch_calorie_mode')}
                data={[...WATCH_CALORIE_MODE_OPTIONS]}
                value={form.watchCalorieMode}
                onChange={(modo) => update({ watchCalorieMode: (modo as NutritionWatchCalorieMode | null) ?? DEFAULT_WATCH_CALORIE_MODE })}
                allowDeselect={false}
                data-testid="plano-calorias-relogio"
              />
            </Linha>
          )}

          <Stack gap="xs">
            <Switch
              label="Definir as gramas manualmente"
              description="Você fixa proteína, carboidrato e gordura em gramas; proteína (g/kg) e gordura (%) da estratégia não valem. As kcal e a % de cada macro vêm do motor, do rascunho já salvo. O motor confere as faixas, avisa e precisa do seu peso registrado."
              checked={form.manualOn}
              // Exclusivo com o ajuste percentual: ligar um desliga o outro, e os valores do outro ficam guardados.
              onChange={(event) => update({ manualOn: event.currentTarget.checked, ...(event.currentTarget.checked ? { balanceOn: false } : {}) })}
            />
            <Revelar aberto={form.manualOn}>
              <Stack gap="xs">
              <Linha>
                <Select
                  label="Gramas manuais e treino"
                  {...AJUDA_ABAIXO}
                  description={MANUAL_TRAINING_MODE_HINTS[modosManuais.includes(form.manualMode) ? form.manualMode : DEFAULT_MANUAL_TRAINING_MODE]}
                  data={MANUAL_TRAINING_MODE_OPTIONS.filter((opcao) => modosManuais.includes(opcao.value))}
                  value={modosManuais.includes(form.manualMode) ? form.manualMode : DEFAULT_MANUAL_TRAINING_MODE}
                  onChange={(manualMode) => update({ manualMode: manualMode ?? DEFAULT_MANUAL_TRAINING_MODE })}
                  allowDeselect={false}
                />
              </Linha>
              <Linha>
                <NumberInput
                  label="Proteína (g)"
                  {...AJUDA_ABAIXO}
                  description={shareText(shares?.protein)}
                  value={form.manualProtein}
                  onChange={(manualProtein) => update({ manualProtein })}
                  min={0}
                  decimalScale={0}
                  inputMode="numeric"
                />
                <NumberInput
                  label="Carboidrato (g)"
                  {...AJUDA_ABAIXO}
                  description={shareText(shares?.carb)}
                  value={form.manualCarb}
                  onChange={(manualCarb) => update({ manualCarb })}
                  min={0}
                  decimalScale={0}
                  inputMode="numeric"
                />
                <NumberInput
                  label="Gordura (g)"
                  {...AJUDA_ABAIXO}
                  description={shareText(shares?.fat)}
                  value={form.manualFat}
                  onChange={(manualFat) => update({ manualFat })}
                  min={0}
                  decimalScale={0}
                  inputMode="numeric"
                />
              </Linha>
              {preview && !semSalvar && (
                <Text size="xs" c="var(--mf-ink-2)" data-testid="manual-energia">
                  Energia do rascunho salvo: {formatKcal(preview.target.kcal)}
                </Text>
              )}
              </Stack>
            </Revelar>
          </Stack>

          {usaRitmo && (
            <Select
              label="Como definir o déficit"
              placeholder="Escolha…"
              data={[
                { value: 'percentual', label: 'Percentual do gasto' },
                { value: 'ritmo', label: 'Ritmo de perda' },
              ]}
              value={precisaEscolher ? null : balanceOn ? 'percentual' : 'ritmo'}
              allowDeselect={false}
              onChange={(modo) => {
                if (modo) update({ deficitChosen: true, balanceOn: modo === 'percentual', ...(modo === 'percentual' ? { manualOn: false } : {}) });
              }}
              error={precisaEscolher ? 'Escolha como definir o déficit: percentual do gasto ou ritmo de perda' : undefined}
              data-testid="deficit-modo"
            />
          )}
          <Stack gap="xs">
            {/* Cutting escolhe o modo no Select acima; o Switch fica para os demais (superávit, manutenção). */}
            {!usaRitmo && (
              <Switch
                label="Ajuste calórico percentual (% do gasto)"
                description={
                  form.strategy && balanceMax == null
                    ? calorieBalanceLabel('param_not_applicable:balance_share')
                    : 'Déficit ou superávit em % do gasto diário estimado para manutenção (pelo "Gasto do treino" escolhido), com proteína e gordura em g/kg do peso registrado. As kcal e as gramas vêm do motor, na prévia do rascunho salvo. Não vale junto com as gramas manuais.'
                }
                checked={balanceOn}
                disabled={balanceMax == null}
                onChange={(event) => update({ deficitChosen: true, balanceOn: event.currentTarget.checked, ...(event.currentTarget.checked ? { manualOn: false } : {}) })}
                data-testid="ajuste-percentual"
              />
            )}
            <Revelar aberto={balanceOn}>
              <Stack gap="xs">
              <SegmentedControl
                aria-label="Déficit ou superávit"
                data={CALORIE_BALANCE_STRATEGIES.map((codigo) => ({ value: codigo, label: calorieBalanceDirection(codigo) ?? codigo }))}
                value={form.strategy ?? ''}
                // Só a direção muda: proteína, % e gordura digitados ficam (os defaults da estratégia não sobrescrevem).
                onChange={(strategy) => update({ strategy })}
                data-testid="ajuste-direcao"
              />
              <Linha>
                <NumberInput
                  label={`${direcao ?? 'Ajuste calórico'} (% do gasto)`}
                  {...AJUDA_ABAIXO}
                  description={`Máximo do motor: ${balanceMaxPercent?.toLocaleString('pt-BR')}% do gasto de manutenção.`}
                  value={form.balancePercent}
                  onChange={(balancePercent) => update({ balancePercent })}
                  min={0}
                  max={balanceMaxPercent ?? undefined}
                  allowNegative={false}
                  step={1}
                  decimalScale={CALORIE_BALANCE_RANGES.percent_decimals}
                  decimalSeparator=","
                  suffix="%"
                  error={erroDoCampo('balance_share')}
                />
                <NumberInput
                  label="Gordura (g/kg)"
                  {...AJUDA_ABAIXO}
                  description={['Por kg do peso corporal total registrado.', rangeHint(calorieBalanceFatWarningRange(form.strategy), ' g/kg')]
                    .filter(Boolean)
                    .join(' · ')}
                  value={form.balanceFat}
                  onChange={(balanceFat) => update({ balanceFat })}
                  min={0}
                  allowNegative={false}
                  step={0.1}
                  decimalScale={CALORIE_BALANCE_RANGES.g_per_kg_decimals}
                  decimalSeparator=","
                  error={erroDoCampo('fat_g_per_kg')}
                />
              </Linha>
              </Stack>
            </Revelar>
          </Stack>

          {ranges && (
            <Stack gap="md">
              <Revelar aberto={(usaRitmo && !balanceOn && !precisaEscolher) || (usaSuperavit && !balanceOn)}>
                <Linha>
                  {usaRitmo && !balanceOn && !precisaEscolher && (
                    <NumberInput
                      label="Ritmo de perda (% do peso por semana)"
                      {...AJUDA_ABAIXO}
                      description={rangeHint(ranges.weekly_rate_share, '%', true)}
                      value={form.ratePercent}
                      onChange={(ratePercent) => update({ ratePercent })}
                      {...percentBounds(ranges.weekly_rate_share)}
                      step={0.1}
                      decimalScale={2}
                      decimalSeparator=","
                      suffix="%"
                    />
                  )}
                  {usaSuperavit && !balanceOn && (
                    <NumberInput
                      label="Superávit (% do gasto)"
                      {...AJUDA_ABAIXO}
                      description={rangeHint(surplusRange, '%', true)}
                      value={form.surplusPercent}
                      onChange={(surplusPercent) => update({ surplusPercent })}
                      {...percentBounds(surplusRange)}
                      step={1}
                      decimalScale={1}
                      decimalSeparator=","
                      suffix="%"
                    />
                  )}
                </Linha>
              </Revelar>
              {!form.manualOn && !balanceOn && !precisaEscolher && (
                <Stack gap={4} data-testid="gordura-campo">
                  <Linha>
                    <Select
                      label="Unidade da gordura"
                      data={[
                        { value: 'percent', label: '% das kcal' },
                        { value: 'gkg', label: 'g/kg' },
                      ]}
                      value={form.fatUnit}
                      onChange={(fatUnit) => update({ fatUnit: fatUnit === 'gkg' ? 'gkg' : 'percent' })}
                      allowDeselect={false}
                      data-testid="gordura-unidade"
                    />
                    {form.fatUnit === 'gkg' ? (
                      <NumberInput
                        label="Gordura (g/kg)"
                        {...AJUDA_ABAIXO}
                        description={['Por kg do peso corporal total registrado.', rangeHint(fatGPerKgWarningRange(form.strategy), ' g/kg')]
                          .filter(Boolean)
                          .join(' · ')}
                        value={form.fatGPerKg}
                        onChange={(fatGPerKg) => update({ fatGPerKg })}
                        min={0}
                        allowNegative={false}
                        step={0.1}
                        decimalScale={FAT_G_PER_KG_DECIMALS}
                        decimalSeparator=","
                        error={erroDoCampo('fat_g_per_kg') ?? (gkgVazio ? FAT_G_PER_KG_LABELS['param_out_of_range:fat_g_per_kg'] : undefined)}
                        data-testid="gordura-gkg"
                      />
                    ) : (
                      <NumberInput
                        label="Gordura (% das kcal)"
                        {...AJUDA_ABAIXO}
                        description={rangeHint(ranges.fat_kcal_share, '%', true)}
                        value={form.fatPercent}
                        onChange={(fatPercent) => update({ fatPercent })}
                        {...percentBounds(ranges.fat_kcal_share)}
                        step={1}
                        decimalScale={1}
                        decimalSeparator=","
                        suffix="%"
                      />
                    )}
                  </Linha>
                  {fatGkgOn && preview && !semSalvar && (
                    <Text size="xs" c="var(--mf-ink-2)" data-testid="gordura-gkg-previa">
                      Rascunho salvo: {formatKcal(preview.target.kcal)} · proteína {formatNumberOrDash(preview.target.protein_g, 0)} g ·
                      carboidrato {formatNumberOrDash(preview.target.carbs_g, 0)} g · gordura {formatNumberOrDash(preview.target.fat_g, 0)} g
                      {preview.calorie_balance?.weight_kg != null
                        ? ` · peso de referência ${formatNumberOrDash(preview.calorie_balance.weight_kg, 1)} kg`
                        : ''}
                    </Text>
                  )}
                </Stack>
              )}
              {form.fatUnit === 'gkg' && (form.manualOn || balanceOn) && (
                <Text size="sm" c="var(--mf-ink-2)" data-testid="gordura-gkg-oculta">
                  {FAT_G_PER_KG_LABELS.fat_g_per_kg_with_balance_or_manual_targets}
                </Text>
              )}
              {balanceOn && (
                <Text size="sm" c="var(--mf-ink-2)" data-testid="ajuste-percentual-oculta">
                  No ajuste calórico percentual, gordura (% das kcal), ritmo, superávit e carboidrato mínimo não se aplicam: a
                  meta sai do percentual sobre o gasto.
                </Text>
              )}
              {usaAjusteManutencao && !!ajusteManutencao && (
                <Text size="sm" c="var(--mf-ink-2)">
                  Ajuste da manutenção em vigor: {ajusteManutencao > 0 ? '+' : ''}
                  {ajusteManutencao} kcal por dia sobre o gasto. Quem o muda é o check-in semanal; salvar mantém o valor.
                </Text>
              )}
              {(!form.manualOn || (usaCarboMinimo && !balanceOn && !precisaEscolher && !fatGkgOn)) && (
                <Linha>
                  {!form.manualOn && (
                    <NumberInput
                      label="Proteína (g/kg)"
                      {...AJUDA_ABAIXO}
                      description={[proteinBasis, rangeHint(ranges.protein_g_per_kg, ' g/kg')].filter(Boolean).join(' · ')}
                      value={form.protein}
                      onChange={(protein) => update({ protein })}
                      {...bounds(ranges.protein_g_per_kg)}
                      step={0.1}
                      decimalScale={2}
                      decimalSeparator=","
                      error={erroDoCampo('protein_g_per_kg')}
                    />
                  )}
                  {usaCarboMinimo && !balanceOn && !precisaEscolher && !fatGkgOn && (
                    <NumberInput
                      label="Carboidrato mínimo (g/kg)"
                      {...AJUDA_ABAIXO}
                      description={rangeHint(ranges.carb_min_g_per_kg, ' g/kg')}
                      value={form.carbMin}
                      onChange={(carbMin) => update({ carbMin })}
                      {...bounds(ranges.carb_min_g_per_kg)}
                      step={0.5}
                      decimalScale={2}
                      decimalSeparator=","
                    />
                  )}
                </Linha>
              )}
            </Stack>
          )}

          <Linha>
            <Select
              label="Prioridade de macros"
              {...AJUDA_ABAIXO}
              description={
                balanceOn
                  ? 'No ajuste calórico percentual a gordura fica em g/kg: a prioridade não se aplica e o plano usa a equilibrada.'
                  : fatGkgOn
                    ? FAT_G_PER_KG_LABELS.fat_g_per_kg_with_macro_priority
                    : 'Como o motor reparte as calorias que sobram depois da proteína.'
              }
              data={[...MACRO_PRIORITY_OPTIONS]}
              value={form.macroPriority}
              onChange={(macroPriority) => update({ macroPriority: macroPriority ?? DEFAULT_MACRO_PRIORITY })}
              disabled={form.manualOn || balanceOn || fatGkgOn}
              allowDeselect={false}
            />
          </Linha>

          {weeklyBalanceApplies(form.tdeeMode) && (
            <Stack gap={4} data-testid="equilibrio-semanal">
              <Switch
                label="Equilibrar na semana"
                description="Distribui o alvo da semana pelos dias conforme o gasto de cada um. Não vale com gramas manuais."
                checked={form.weeklyBalance}
                onChange={(event) => update({ weeklyBalance: event.currentTarget.checked })}
                data-testid="equilibrio-chave"
              />
              <Revelar aberto={form.weeklyBalance}>
                <Linha>
                  <NumberInput
                    label="Piso diário (kcal)"
                    placeholder="TMB"
                    value={form.weeklyFloor}
                    onChange={(weeklyFloor) => update({ weeklyFloor })}
                    min={WEEKLY_BALANCE_FLOOR_RANGE[0]}
                    max={WEEKLY_BALANCE_FLOOR_RANGE[1]}
                    allowNegative={false}
                    allowDecimal={false}
                    inputMode="numeric"
                    clampBehavior="none"
                    error={erroPiso}
                    data-testid="equilibrio-piso"
                  />
                  <NumberInput
                    label="Teto diário (kcal)"
                    placeholder="sem teto"
                    value={form.weeklyCap}
                    onChange={(weeklyCap) => update({ weeklyCap })}
                    min={WEEKLY_BALANCE_CAP_RANGE[0]}
                    max={WEEKLY_BALANCE_CAP_RANGE[1]}
                    allowNegative={false}
                    allowDecimal={false}
                    inputMode="numeric"
                    clampBehavior="none"
                    error={erroTeto}
                    data-testid="equilibrio-teto"
                  />
                </Linha>
              </Revelar>
            </Stack>
          )}

          <PlanCycleDays
            enabled={form.cycleOn}
            // Ao limpar o ciclo a política volta ao padrão (o motor recusa compensação sem ciclo).
            onEnabledChange={(cycleOn) => update({ cycleOn })}
            policy={form.cyclePolicy}
            onPolicyChange={(cyclePolicy) => update({ cyclePolicy })}
            value={form.cycleDays}
            onChange={(cycleDays) => update({ cycleDays })}
            userId={userId}
            week={semSalvar ? undefined : preview?.week}
            manualOn={form.manualOn}
            ignoredManualLabel={semSalvar ? null : ignoredManualLabel(preview)}
          />
          {form.cycleOn && preview && !semSalvar && <NutritionLimitations items={withoutDayWarnings(preview.warnings, preview.week)} title="Avisos do rascunho salvo" />}

          {ehCutting && (
            <PlanBreakRefeed
              protocol={form.breakProtocol}
              onProtocolChange={(breakProtocol) => update({ breakProtocol })}
              days={form.refeedDays}
              onDaysChange={(refeedDays) => update({ refeedDays })}
            />
          )}

          <Linha>
              <NumberInput
                label="Refeições por dia"
                {...AJUDA_ABAIXO}
                description={rangeHint(NUTRITION_FORM_RANGES.meals_per_day, '')}
                value={form.meals}
                onChange={(meals) => update({ meals })}
                {...bounds(NUTRITION_FORM_RANGES.meals_per_day)}
                allowDecimal={false}
                inputMode="numeric"
              />
          </Linha>

          <Textarea
            label="Observações"
            value={form.notes}
            onChange={(event) => update({ notes: event.currentTarget.value })}
            maxLength={1000}
            autosize
            minRows={2}
          />
        </Stack>
      </Fieldset>

      {erro && <NutritionLimitations items={erro.items} title={erro.message} tone="error" />}
      {erro && erro.items.length === 0 && (
        <Text c="red" size="sm">
          {erro.message}
        </Text>
      )}

      {/* Barra de ações presa ao rodapé do shell mobile, acima da safe-area do aparelho. */}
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
        <Button variant="default" onClick={onCancel}>
          Cancelar
        </Button>
        <Button
          color="mf"
          onClick={salvar}
          loading={saveMutation.isPending}
          // Bloqueio de validação só avisa (aria-disabled): o clique leva ao primeiro campo inválido.
          aria-disabled={bloqueado || undefined}
          data-disabled={bloqueado || undefined}
          disabled={!form.strategy || sugestaoPendente}
        >
          Salvar rascunho
        </Button>
      </Group>
      <Text size="xs" c="var(--mf-ink-2)">
        O rascunho não muda nenhuma meta até ser publicado.
      </Text>
    </Stack>
  );
}
