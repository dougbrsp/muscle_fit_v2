'use client';

import { Badge, Button } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { Suspense, useMemo, useState } from 'react';
import { CartesianGrid, ComposedChart, Line, ReferenceLine, Scatter, Tooltip, XAxis, YAxis } from 'recharts';
import {
  chartColors,
  seriesDash,
  useChartScheme,
  CHART_GRID_STROKE,
  CHART_TOOLTIP_CONTENT_STYLE,
  CHART_TOOLTIP_ITEM_STYLE,
  CHART_TOOLTIP_LABEL_STYLE,
} from '@/components/charts/chartTheme';
import { UnifiedE1rmChart } from '@/components/charts/UnifiedE1rmChart';
import { StatusBadge } from '@/components/dashboard/StatusBadge';
import { TrendBadge } from '@/components/dashboard/TrendBadge';
import { TrainingGoalBadge } from '@/components/TrainingGoalBadge';
import {
  dashboardKeys,
  fetchExerciseOptions,
  fetchProgression,
  fetchProgressionByMuscleGroup,
  fetchProgressionSuggestion,
  fetchProgressionTrend,
  fetchProgressionStall,
  fetchStrengthPanel,
} from '@/lib/dashboard-api';
import { useDashboardFilters } from '@/lib/dashboard-filters';
import { performanceTooltip } from '@/lib/dashboard-muscle-performance';
import { EM_DASH, fmtDate, fmtInt, fmtKg, fmtKgTotal, fmtRpe, fmtSignedPercent } from '@/lib/dashboard-format';
import type { MuscleGroupProgressionResponse, ProgressionSessionItem } from '@/lib/dashboard-v2-types';
import { groupCompositionText, type ProgressionScope } from '@/lib/progression-scope';
import { FORM_PRACTICE_LABEL, isFormPracticeRow } from '@/lib/form-practice';
import { loadConventionLabel } from '@/lib/equipment-exercises-types';
import { exerciseProgressHref, fatigueContextLabel, statusReasonsText } from '@/lib/exercise-progress';
import { INTENSITY_STATUS_COLORS, INTENSITY_STATUS_LABELS } from '@/lib/intensity-status';
import { buildProgressionChart, formPracticeSessionsNote, isSessionE1rmReliable, sessionLoad, sessionRepsText } from '@/lib/progression-chart';
import { rpeExpectedCountsText } from '@/lib/rpe-expected-vs-actual';
import { strengthPanelRows, topSetCaption, topSetText } from '@/lib/strength-panel';
import {
  ALL_GOALS,
  defaultGoalValue,
  goalQueryParam,
  isHighlightedGoal,
  sessionGoalFilterOptions,
} from '@/lib/training-goal-filter';
import { useTrainingGoals } from '@/lib/training-goals';
import {
  STALL_HELP_TEXT,
  STALL_MODE_LABELS,
  STALL_STATUS_LABELS,
  stallContextText,
  stallCoverageNotice,
  stallExecutionText,
  stallExposuresText,
  stallGroups,
  stallProgressionText,
  type StallMode,
} from '@/app/(app)/dashboard/progressao/ExerciseStallPanel';
import {
  BottomSheet,
  DataCard,
  EmptyState,
  ListBlock,
  ListGroup,
  ListRow,
  MOBILE_CHART_AXIS,
  MOBILE_CHART_MARGIN,
  MobileChart,
  ResponsiveDataList,
  ScreenHeader,
  SegmentedFilter,
  useOnlineStatus,
} from '../../ui';
import styles from './evolucao.module.css';
import { plural } from './pure';
import { BlockSkeleton, PeriodFilter, QueryGate, SectionJump } from './shared';

export function ProgressaoScreen() {
  return (
    <Suspense fallback={<BlockSkeleton rows={4} label="Carregando progressão" />}>
      <ProgressaoContent />
    </Suspense>
  );
}

function ProgressaoContent() {
  const { filters, setFilters, windowQuery, rangeError } = useDashboardFilters();
  const goals = useTrainingGoals().data;
  const [goalFilter, setGoalFilter] = useState<string>(ALL_GOALS);
  const goal = goalQueryParam(goals, goalFilter);
  return (
    <>
      <ScreenHeader title="Progressão" subtitle="Por grupo muscular e, abaixo, por exercício com veredito de tendência." />
      <PeriodFilter filters={filters} setFilters={setFilters} rangeError={rangeError} />
      <SectionJump
        items={[
          { id: 'sec-exercicio', label: 'Detalhe por exercício' },
          { id: 'sec-grupos', label: 'Grupos musculares' },
          { id: 'sec-forca', label: 'Força' },
          { id: 'sec-parada', label: 'Sem progressão' },
        ]}
      />
      <div id="sec-grupos" />
      <GruposSection window={windowQuery} />
      <div id="sec-forca" />
      <ForcaSection window={windowQuery} />
      <div id="sec-parada" />
      <ParadaSection goal={goal} />
      <div id="sec-exercicio" />
      <ExercicioSection goals={goals} goalFilter={goalFilter} setGoalFilter={setGoalFilter} goal={goal} />
    </>
  );
}

// ---------------------------------------------------------------------------
// Grupos musculares
// ---------------------------------------------------------------------------

type GrupoItem = NonNullable<Awaited<ReturnType<typeof fetchProgressionByMuscleGroup>>['items']>[number];

function GruposSection({ window }: { window: ReturnType<typeof useDashboardFilters>['windowQuery'] }) {
  const { filters } = useDashboardFilters();
  const query = useQuery({
    queryKey: dashboardKeys.progressionByMuscleGroup(window),
    queryFn: () => fetchProgressionByMuscleGroup(window),
  });
  const [open, setOpen] = useState<GrupoItem | null>(null);
  const [help, { open: openHelp, close: closeHelp }] = useDisclosure(false);

  return (
    <QueryGate query={query} title="progressão por grupo" rows={4}>
      {(data) => (
        <>
          {!data.degraded && data.exercise_progression ? (
            <ListGroup title="Progressão por exercício" footer={`${fmtInt(data.exercise_progression.counts.comparable_total)} exercícios comparáveis, de ${fmtDate(data.exercise_progression.period_start)} a ${fmtDate(data.exercise_progression.period_end)}.${data.exercise_progression.truncated ? ' Leitura parcial: janela muito longa; considere uma janela menor.' : ''}`}>
              <ListBlock>
                <p className={styles.headline}>{data.exercise_progression.answer}</p>
                <div className={styles.badges} style={{ marginTop: 10 }}>
                  {(
                    [
                      ['PROGRESSING', data.exercise_progression.counts.progressing],
                      ['STABLE', data.exercise_progression.counts.stable],
                      ['PLATEAU_SUSPECTED', data.exercise_progression.counts.plateau_suspected],
                      ['REGRESSING', data.exercise_progression.counts.regressing],
                    ] as const
                  ).map(([code, count]) => (
                    <StatusBadge key={code} domain="exerciseProgression" code={code} size="xs" suffix={` ${count}`} />
                  ))}
                </div>
                <ScopeLine scope={data.exercise_status_scope} />
              </ListBlock>
            </ListGroup>
          ) : null}
          <ListGroup
            title="Tendência por grupo muscular"
            footer={`Compara a janela atual com a anterior de mesmo tamanho (${fmtDate(data.current_from)}–${fmtDate(data.current_to)} × ${fmtDate(data.previous_from)}–${fmtDate(data.previous_to)}).${data.performance_change_scope?.label ? ` O percentual em destaque é a variação de e1RM (${data.performance_change_scope.label}), informativa: não é o status.` : ''}`}
          >
            <ListRow title="Como ler esta tela" subtitle="Volume, desempenho e status do grupo" onClick={openHelp} />
          </ListGroup>
          <ResponsiveDataList
            aria-label="Progressão por grupo muscular"
            variant="cards"
            items={data.items}
            getKey={(i) => i.muscle_group_id}
            emptyTitle="Sem séries no período"
            emptyDescription="Nenhuma série de trabalho registrada na janela escolhida nem no período anterior."
            renderItem={(i) => (
              <DataCard
                title={
                  <>
                    {i.muscle_group_name ?? `Grupo ${i.muscle_group_id}`}
                    {data.performance_status_scope?.label ? (
                      <span className={styles.meta} style={{ display: 'block', fontWeight: 400 }}>
                        {data.performance_status_scope.label}
                      </span>
                    ) : null}
                  </>
                }
                value={i.performance_change_pct != null ? fmtSignedPercent(i.performance_change_pct) : EM_DASH}
                status={<StatusBadge domain="muscleGroupProgression" code={i.performance_status} size="xs" />}
                secondary={[
                  { label: 'Volume', value: i.change_pct != null ? fmtSignedPercent(i.change_pct) : EM_DASH },
                  { label: 'Trilha', value: i.phase ?? EM_DASH },
                ]}
                onClick={() => setOpen(i)}
              />
            )}
          />
          <BottomSheet opened={open !== null} onClose={() => setOpen(null)} title={open?.muscle_group_name ?? 'Grupo'}>
            {open ? <GrupoDetalhe filters={filters} item={open} degraded={data.degraded === true} minSessions={data.min_sessions_per_window} scopes={data} /> : null}
          </BottomSheet>
          <BottomSheet opened={help} onClose={closeHelp} title="Como ler">
            <ListGroup>
              <ListBlock>
                <p className={styles.body}>
                  <strong>Status do grupo</strong>: agregação ponderada dos status dos exercícios do grupo (mesma regra da home), na janela
                  atual.
                </p>
                {[data.exercise_status_scope, data.performance_status_scope, data.volume_status_scope, data.performance_change_scope].map((scope) =>
                  scope?.label ? (
                    <p key={scope.code} className={styles.meta}>
                      <strong>{scope.label}</strong>: {scope.description}
                    </p>
                  ) : null,
                )}
                <p className={styles.meta}>
                  <strong>Volume</strong>: tonelagem (carga × reps das séries de trabalho e das técnicas, sem aquecimento, ajuste e séries parciais, ponderada
                  pela ativação muscular), comparada pela média por sessão. Menos volume pode ser planejado e não quer dizer regressão.
                  {` Com menos de ${data.min_sessions_per_window} sessões numa das janelas, não há leitura.`}
                </p>
                <p className={styles.meta}>
                  <strong>Desempenho</strong>: o status vem dos exercícios do grupo. O percentual de e1RM é só informativo (melhor e1RM de
                  cada exercício feito nas duas janelas, no mesmo equipamento) e não define o status.
                </p>
              </ListBlock>
            </ListGroup>
          </BottomSheet>
        </>
      )}
    </QueryGate>
  );
}

/** Escopo da leitura (o que o selo compara): rótulo visível, frase no `title`. */
function ScopeLine({ scope }: { scope: ProgressionScope | null | undefined }) {
  if (!scope?.label) return null;
  return (
    <p className={styles.meta} title={scope.description || undefined}>
      {scope.label}
    </p>
  );
}

function GrupoDetalhe({
  item,
  degraded,
  minSessions,
  scopes,
  filters,
}: {
  filters: ReturnType<typeof useDashboardFilters>['filters'];
  item: GrupoItem;
  degraded: boolean;
  minSessions: number;
  scopes: MuscleGroupProgressionResponse;
}) {
  const composicao = groupCompositionText(item.progression_counts);
  const tooltip = performanceTooltip(item, degraded);
  void minSessions;
  return (
    <>
      <ListGroup title="Status">
        <ListBlock>
          <div className={styles.badges}>
            <StatusBadge domain="muscleGroupVolume" code={item.volume_status} size="sm" />
          </div>
          <ScopeLine scope={scopes.volume_status_scope} />
          <div className={styles.badges} style={{ marginTop: 10 }}>
            <StatusBadge domain="muscleGroupProgression" code={item.performance_status} size="sm" />
          </div>
          <ScopeLine scope={scopes.performance_status_scope} />
          {composicao ? <p className={styles.meta}>Exercícios do grupo: {composicao}</p> : null}
          <p className={styles.meta}>
            Volume {item.change_pct != null ? fmtSignedPercent(item.change_pct) : EM_DASH} (média por sessão; tonelagem total{' '}
            {fmtSignedPercent(item.total_change_pct)}). Variação de e1RM{' '}
            {item.performance_change_pct != null ? fmtSignedPercent(item.performance_change_pct) : EM_DASH}
            {scopes.performance_change_scope?.label ? ` (${scopes.performance_change_scope.label}; não é o status)` : ''}.
          </p>
          {item.performance_exercises_excluded > 0 && item.performance_change_pct != null ? (
            <p className={styles.meta}>{fmtInt(item.performance_exercises_excluded)} atípico(s) fora do cálculo</p>
          ) : null}
        </ListBlock>
      </ListGroup>
      <ListGroup title="Períodos">
        <ListRow
          title="Atual"
          subtitle={`${fmtInt(item.current_sets)} séries · ${fmtInt(item.current_sessions ?? 0)} sessões${item.current_tonnage_per_session_kg != null ? ` · ${fmtKgTotal(item.current_tonnage_per_session_kg)} por sessão` : ''}`}
          value={fmtKgTotal(item.current_tonnage_kg)}
        />
        <ListRow
          title="Anterior"
          subtitle={`${fmtInt(item.previous_sets)} séries · ${fmtInt(item.previous_sessions ?? 0)} sessões${item.previous_tonnage_per_session_kg != null ? ` · ${fmtKgTotal(item.previous_tonnage_per_session_kg)} por sessão` : ''}`}
          value={fmtKgTotal(item.previous_tonnage_kg)}
        />
      </ListGroup>
      {item.performance_exercises?.some((ex) => ex.status) ? (
        <ListGroup title="Status por exercício" footer={scopes.exercise_status_scope?.label}>
          {item.performance_exercises.filter((ex) => ex.status).map((ex) => (
            <ListBlock key={ex.exercise_id}>
              <p className={styles.body} style={{ marginTop: 0 }}>
                {Number.isInteger(ex.exercise_id) && ex.exercise_id > 0 ? (
                  <Link
                    href={exerciseProgressHref(ex.exercise_id, filters)}
                    style={{ color: 'var(--m-accent)', textDecoration: 'underline' }}
                  >
                    {ex.exercise_name ?? `Exercício ${ex.exercise_id}`}
                  </Link>
                ) : (
                  (ex.exercise_name ?? `Exercício ${ex.exercise_id}`)
                )}
              </p>
              <div className={styles.badges}>
                <StatusBadge domain="exerciseProgression" code={ex.status} size="xs" />
              </div>
            </ListBlock>
          ))}
        </ListGroup>
      ) : null}
      {tooltip ? (
        <ListGroup title="Desempenho: detalhe">
          <ListBlock>
            <p className={`${styles.body} ${styles.pre}`}>{tooltip}</p>
          </ListBlock>
        </ListGroup>
      ) : null}
    </>
  );
}

// ---------------------------------------------------------------------------
// Onde parei de progredir (#396): ordens e contadores prontos da API
// ---------------------------------------------------------------------------

function ParadaSection({ goal }: { goal: ReturnType<typeof goalQueryParam> }) {
  const { filters } = useDashboardFilters();
  const [mode, setMode] = useState<StallMode>('exposures');
  const query = useQuery({
    queryKey: dashboardKeys.progressionStall(goal),
    queryFn: () => fetchProgressionStall(goal),
    retry: false, // painel complementar: erro não derruba a tela
  });
  return (
    <QueryGate query={query} title="exercícios sem progressão" rows={3}>
      {(data) => {
        const { ranked, insufficient } = stallGroups(data, mode);
        const notice = stallCoverageNotice(data);
        const row = (item: (typeof ranked)[number]) => {
          const context = stallContextText(item);
          return (
            <ListBlock key={item.exercise_id}>
              <Link
                href={exerciseProgressHref(item.exercise_id, filters)}
                className={styles.headline}
                style={{ color: 'var(--m-accent)', textDecoration: 'none' }}
              >
                {item.name ?? `Exercício ${item.exercise_id}`}
              </Link>
              <p className={styles.meta}>
                {STALL_STATUS_LABELS[item.status]}
                {context ? ` · ${context}` : ''}
              </p>
              {item.status !== 'insufficient_data' ? (
                <>
                  <p className={styles.meta}>Última progressão: {stallProgressionText(item)}</p>
                  <p className={styles.meta}>{stallExposuresText(item)}</p>
                </>
              ) : null}
              <p className={styles.meta}>Última execução: {stallExecutionText(item)}</p>
            </ListBlock>
          );
        };
        return (
          <>
            <SegmentedFilter
              label="Ordenar por"
              value={mode}
              onChange={setMode}
              options={(Object.keys(STALL_MODE_LABELS) as StallMode[]).map((v) => ({ value: v, label: STALL_MODE_LABELS[v] }))}
            />
            <ListGroup title="Onde parei de progredir" footer={`${STALL_HELP_TEXT}${notice ? ` ${notice}` : ''}`}>
              {ranked.length === 0 ? (
                <ListBlock>
                  <p className={styles.meta}>
                    {insufficient.length === 0
                      ? 'Nenhum exercício com histórico para avaliar.'
                      : 'Nenhum exercício com histórico suficiente para ranquear.'}
                  </p>
                </ListBlock>
              ) : (
                ranked.map(row)
              )}
            </ListGroup>
            {insufficient.length > 0 ? <ListGroup title="Dados insuficientes">{insufficient.map(row)}</ListGroup> : null}
          </>
        );
      }}
    </QueryGate>
  );
}

// ---------------------------------------------------------------------------
// Força
// ---------------------------------------------------------------------------

function ForcaSection({ window }: { window: ReturnType<typeof useDashboardFilters>['windowQuery'] }) {
  const { filters } = useDashboardFilters();
  const query = useQuery({
    queryKey: dashboardKeys.strengthPanel(window),
    queryFn: () => fetchStrengthPanel(window),
    retry: false, // painel complementar: erro não derruba a tela
  });
  const rows = useMemo(() => strengthPanelRows(query.data), [query.data]);
  if (rows.length === 0) return null;
  return (
    <ListGroup
      title={`${query.data?.training_goal_label ? `${query.data.training_goal_label}: ` : ''}compostos principais`}
      footer="1RM estimado (Epley + RIR): estimativa, não medida. Top set = carga de topo × mais repetições nas séries de topo. Pontos destacados = sessões de força; deload fica fora da linha."
    >
      {rows.map((row) => (
        <ListBlock key={row.exerciseId}>
          <Link
            href={exerciseProgressHref(row.exerciseId, filters)}
            className={styles.headline}
            style={{ color: 'var(--m-accent)', textDecoration: 'none' }}
          >
            {row.name}
          </Link>
          <p className={styles.meta}>
            {plural(row.strengthSessions, 'sessão', 'sessões')} de força · 1RM estimado {fmtKg(row.latestE1rm)}
            {row.latestE1rmDate ? ` (${fmtDate(row.latestE1rmDate)})` : ''} · melhor {fmtKg(row.bestE1rm)}
            {row.bestE1rmReliable === false ? ' (pouco confiável)' : ''}
          </p>
          <p className={styles.meta}>
            Último top set: {topSetText(row.lastTopSet)}
            {topSetCaption(row.lastTopSet) ? ` em ${topSetCaption(row.lastTopSet)}` : ''}
          </p>
          {row.chart.hasSeries ? (
            <div style={{ height: 140, marginTop: 8 }}>
              <UnifiedE1rmChart chart={row.chart} compact />
            </div>
          ) : null}
        </ListBlock>
      ))}
    </ListGroup>
  );
}

// ---------------------------------------------------------------------------
// Detalhe por exercício
// ---------------------------------------------------------------------------

function ExercicioSection({
  goals,
  goalFilter,
  setGoalFilter,
  goal,
}: {
  goals: ReturnType<typeof useTrainingGoals>['data'];
  goalFilter: string;
  setGoalFilter: (v: string) => void;
  goal: ReturnType<typeof goalQueryParam>;
}) {
  const scheme = useChartScheme();
  const colors = chartColors(scheme);
  const { filters, setFilters, dayRange } = useDashboardFilters();
  const [picker, { open: openPicker, close: closePicker }] = useDisclosure(false);
  const [sessao, setSessao] = useState<ProgressionSessionItem | null>(null);
  const defaultGoal = defaultGoalValue(goals);
  const mappingId = filters.exerciseMappingId;

  const optionsQuery = useQuery({
    queryKey: dashboardKeys.exerciseOptions(),
    queryFn: fetchExerciseOptions,
    staleTime: 5 * 60_000,
  });
  const progressionQuery = useQuery({
    queryKey: dashboardKeys.progression(mappingId, dayRange, goal),
    queryFn: () => fetchProgression(mappingId, dayRange, goal),
    enabled: mappingId != null,
  });
  const trendQuery = useQuery({
    queryKey: dashboardKeys.progressionTrend(mappingId, dayRange, goal),
    queryFn: () => fetchProgressionTrend(mappingId, dayRange, goal),
    enabled: mappingId != null,
  });
  const suggestionQuery = useQuery({
    queryKey: dashboardKeys.progressionSuggestion(mappingId, goal),
    queryFn: () => fetchProgressionSuggestion(mappingId, goal),
    enabled: mappingId != null,
    retry: false,
  });

  const items = useMemo(() => progressionQuery.data?.items ?? [], [progressionQuery.data]);
  const chart = useMemo(
    () => buildProgressionChart(items, (v) => isHighlightedGoal(v, defaultGoal)),
    [items, defaultGoal],
  );
  const trend = trendQuery.data;
  const reasons = useMemo(() => statusReasonsText(trend?.status_reasons), [trend?.status_reasons]);
  const selected = optionsQuery.data?.items.find((o) => o.id === mappingId);
  const selectedName = selected?.exercise_name || selected?.amazfit_name || filters.exerciseName;

  return (
    <>
      <ListGroup title="Detalhe por exercício">
        <ListRow
          title="Exercício"
          value={selectedName ?? 'Selecionar'}
          onClick={openPicker}
        />
        {mappingId != null ? (
          <ListRow title="Ver progresso com comparabilidade" subtitle="Equipamento e convenção de carga da chave atual" href={exerciseProgressHref(mappingId, filters)} />
        ) : null}
      </ListGroup>

      {goals ? (
        <div className={styles.gap}>
          <SegmentedFilter
            label="Objetivo"
            value={goalQueryParam(goals, goalFilter) ?? ALL_GOALS}
            onChange={setGoalFilter}
            options={sessionGoalFilterOptions(goals).slice(0, 4)}
          />
        </div>
      ) : null}

      <ExercicioPicker
        opened={picker}
        onClose={closePicker}
        query={optionsQuery}
        selectedId={mappingId}
        onPick={(id, name) => {
          setFilters({ exerciseMappingId: id, exerciseName: name });
          closePicker();
        }}
      />

      {mappingId == null ? (
        <EmptyState
          title="Escolha um exercício"
          description="Selecione um exercício para ver a evolução de carga, repetições, RPE e 1RM estimado."
        />
      ) : (
        <QueryGate
          query={progressionQuery}
          title="progressão do exercício"
          rows={3}
        >
          {() => (
            <>
              {trendQuery.isError && !trend ? (
                <ListGroup title="Tendência">
                  <ListBlock>
                    <p className={styles.err} role="alert" style={{ fontSize: 15 }}>
                      Não foi possível carregar o veredito de tendência deste exercício. As sessões abaixo continuam válidas.
                    </p>
                    <Button variant="default" mih={44} mt="sm" onClick={() => void trendQuery.refetch()}>
                      Tentar de novo
                    </Button>
                  </ListBlock>
                </ListGroup>
              ) : null}
              {trend ? (
                <ListGroup title="Tendência">
                  <ListBlock>
                    <div className={styles.badges}>
                      <StatusBadge domain="exerciseProgression" code={trend.status} size="lg" />
                    </div>
                    <ScopeLine scope={trend.status_scope} />
                    {reasons.map((r) => (
                      <p key={r.code} className={styles.body}>
                        • {r.text}
                      </p>
                    ))}
                    {trend.exposures_in_window > 0 ? (
                      <p className={styles.meta}>
                        Comparado em: {trend.equipment_name || 'equipamento não identificado'} · {loadConventionLabel(trend.load_convention)}
                        {trend.load_convention_source === 'default_total' ? ' (assumida)' : ''} ·{' '}
                        {fatigueContextLabel(trend.fatigue_context) ? `condição ${fatigueContextLabel(trend.fatigue_context)} · ` : ''}
                        {fmtInt(trend.comparable_exposures)} de {plural(trend.exposures_in_window, 'exposição', 'exposições')} no período
                      </p>
                    ) : null}
                    {suggestionQuery.data ? (
                      <p className={styles.body} style={{ marginTop: 10 }}>
                        <strong>Sugestão para a próxima sessão:</strong> carga {suggestionQuery.data.load_target || '-'} · reps{' '}
                        {suggestionQuery.data.reps_target}. {suggestionQuery.data.progression_note}{' '}
                        <TrainingGoalBadge value={suggestionQuery.data.training_goal} onlyNonDefault size="xs" />
                      </p>
                    ) : null}
                  </ListBlock>
                </ListGroup>
              ) : null}

              {chart.points.length > 0 ? (
                <ListGroup title="1RM estimado e carga de topo (kg)">
                  <div className={styles.chartBlock}>
                    <MobileChart
                      summary="Só as sessões comparáveis com o veredito (mesmo equipamento e convenção de carga). Ambas as séries estão em kg."
                      label="1RM estimado e carga de topo"
                      height={260}
                    >
                      <ComposedChart data={chart.points} margin={MOBILE_CHART_MARGIN}>
                        <CartesianGrid stroke={CHART_GRID_STROKE} strokeDasharray="3 3" />
                        <XAxis
                          dataKey="xKey"
                          {...MOBILE_CHART_AXIS}
                          tickFormatter={(k: string) => chart.points.find((p) => p.xKey === k)?.label ?? ''}
                        />
                        <YAxis {...MOBILE_CHART_AXIS} width={44} />
                        <Tooltip
                          contentStyle={CHART_TOOLTIP_CONTENT_STYLE}
                          labelStyle={CHART_TOOLTIP_LABEL_STYLE}
                          itemStyle={CHART_TOOLTIP_ITEM_STYLE}
                          labelFormatter={(k) => chart.points.find((p) => p.xKey === String(k))?.label ?? ''}
                        />
                        {chart.points
                          .filter((p) => p.deload)
                          .map((p) => (
                            <ReferenceLine key={`d-${p.xKey}`} x={p.xKey} stroke={colors.compare} strokeDasharray="4 4" />
                          ))}
                        {chart.points
                          .filter((p) => p.formPractice)
                          .map((p) => (
                            <ReferenceLine key={`fp-${p.xKey}`} x={p.xKey} stroke={colors.compare} strokeDasharray="2 4" />
                          ))}
                        <Line type="monotone" dataKey="e1rm" name="1RM estimado" stroke={colors.primary} strokeWidth={2} dot={false} connectNulls />
                        <Line type="monotone" dataKey="carga" name="Carga de topo" stroke={colors.compare} strokeWidth={2} strokeDasharray={seriesDash(1, scheme)} dot={false} connectNulls />
                        {chart.points.some((p) => p.e1rmForca != null) ? (
                          <Scatter dataKey="e1rmForca" name="1RM estimado (força)" fill={colors.secondary} />
                        ) : null}
                      </ComposedChart>
                    </MobileChart>
                  </div>
                  <ListBlock>
                    <p className={styles.meta} style={{ marginTop: 0 }}>
                      {chart.otherKeySessions > 0
                        ? `${plural(chart.otherKeySessions, 'sessão', 'sessões')} em outro equipamento/convenção ficaram fora do gráfico (seguem na lista). `
                        : ''}
                      {chart.unreliableE1rm > 0
                        ? `${fmtInt(chart.unreliableE1rm)} 1RM estimado(s) de séries com mais de 12 repetições omitido(s): pouco confiável(is). `
                        : ''}
                      {(chart.strengthPoints ?? 0) > 0 ? 'Pontos destacados: sessões de força. ' : ''}
                      {(chart.deloadSessions ?? 0) > 0
                        ? `${plural(chart.deloadSessions ?? 0, 'sessão', 'sessões')} de deload marcada(s) (linha tracejada), fora da linha do 1RM estimado. `
                        : ''}
                      {formPracticeSessionsNote(chart.formPracticeSessions)}
                    </p>
                  </ListBlock>
                </ListGroup>
              ) : null}

              <ResponsiveDataList
                aria-label="Sessões do exercício"
                variant="cards"
                items={progressionQuery.data?.items}
                getKey={(i) => i.activity_id}
                emptyTitle="Sem sessões"
                emptyDescription="Nenhuma sessão registrada para este exercício no período selecionado."
                renderItem={(i) => (
                  <DataCard
                    title={fmtDate(i.local_date)}
                    value={fmtKg(sessionLoad(i))}
                    status={<TrendBadge evolution={i.evolution} />}
                    secondary={[
                      { label: 'Reps', value: sessionRepsText(i) ?? '-' },
                      { label: 'RPE', value: fmtRpe(i.avg_rpe) },
                    ]}
                    onClick={() => setSessao(i)}
                  />
                )}
              />
              <BottomSheet opened={sessao !== null} onClose={() => setSessao(null)} title={sessao ? `Sessão de ${fmtDate(sessao.local_date)}` : 'Sessão'}>
                {sessao ? <SessaoDetalhe item={sessao} defaultGoal={defaultGoal} /> : null}
              </BottomSheet>
            </>
          )}
        </QueryGate>
      )}
    </>
  );
}

function SessaoDetalhe({ item, defaultGoal }: { item: ProgressionSessionItem; defaultGoal: string | null }) {
  return (
    <ListGroup>
      <ListRow title="Carga (topo)" value={fmtKg(sessionLoad(item))} />
      <ListRow title="Reps (séries de topo)" value={sessionRepsText(item) ?? '-'} />
      <ListRow title="RPE" value={fmtRpe(item.avg_rpe)} />
      <ListRow title="Séries" value={fmtInt(item.sets_count)} />
      <ListRow
        title="1RM estimado"
        subtitle={item.e1rm != null && !isSessionE1rmReliable(item) ? 'pouco confiável' : undefined}
        value={fmtKg(item.e1rm)}
      />
      <ListBlock>
        <p className={styles.meta} style={{ marginTop: 0 }}>Intensidade</p>
        {item.intensity_status ? (
          <Badge size="md" variant="light" color={INTENSITY_STATUS_COLORS[item.intensity_status] || 'gray'}>
            {INTENSITY_STATUS_LABELS[item.intensity_status] || item.intensity_status}
            {item.rpe_target_effective != null ? ` · alvo ${item.rpe_target_effective}` : ''}
          </Badge>
        ) : (
          <p className={styles.body}>-</p>
        )}
        {rpeExpectedCountsText(item.rpe_vs_expected_counts, item.rpe_vs_expected_labels) ? (
          <p className={styles.meta}>
            RPE vs esperado: {rpeExpectedCountsText(item.rpe_vs_expected_counts, item.rpe_vs_expected_labels)}
          </p>
        ) : null}
        {fatigueContextLabel(item.fatigue_context) ? (
          <p className={styles.meta}>{fatigueContextLabel(item.fatigue_context)}</p>
        ) : null}
        {item.in_verdict_run === false ? (
          <p className={styles.meta}>Fora do veredito.</p>
        ) : null}
        {isHighlightedGoal(item.training_goal, defaultGoal) || item.deload_label || isFormPracticeRow(item) ? (
          <div className={styles.badges} style={{ marginTop: 8 }}>
            <TrainingGoalBadge value={item.training_goal} onlyNonDefault size="xs" />
            {item.deload_label ? (
              <Badge size="xs" variant="outline" color="gray">
                {item.deload_label}
              </Badge>
            ) : null}
            {isFormPracticeRow(item) ? (
              <Badge size="xs" variant="outline" color="gray">
                {FORM_PRACTICE_LABEL}
              </Badge>
            ) : null}
          </div>
        ) : null}
      </ListBlock>
    </ListGroup>
  );
}

type OptionsQuery = ReturnType<typeof useQuery<Awaited<ReturnType<typeof fetchExerciseOptions>>>>;

function ExercicioPicker({
  opened,
  onClose,
  query,
  selectedId,
  onPick,
}: {
  opened: boolean;
  onClose: () => void;
  query: OptionsQuery;
  selectedId: number | null;
  onPick: (id: number | null, name: string | null) => void;
}) {
  const online = useOnlineStatus();
  const [text, setText] = useState('');
  const [group, setGroup] = useState('');
  const all = useMemo(() => query.data?.items ?? [], [query.data]);
  const groups = useMemo(() => {
    const s = new Set<string>();
    for (const o of all) if (o.primary_group) s.add(o.primary_group);
    return Array.from(s).sort((a, b) => a.localeCompare(b, 'pt-BR'));
  }, [all]);
  const norm = text.trim().toLocaleLowerCase('pt-BR');
  const shown = all.filter(
    (o) =>
      (!group || o.primary_group === group) &&
      (!norm || (o.exercise_name || o.amazfit_name || '').toLocaleLowerCase('pt-BR').includes(norm)),
  );
  return (
    <BottomSheet opened={opened} onClose={onClose} title="Escolher exercício">
      <div className={styles.stack}>
        <input
          type="search"
          className={styles.dateInput}
          placeholder="Buscar exercício"
          aria-label="Buscar exercício"
          value={text}
          onChange={(e) => setText(e.currentTarget.value)}
        />
        <select className={styles.dateInput} aria-label="Grupo muscular" value={group} onChange={(e) => setGroup(e.currentTarget.value)}>
          <option value="">Todos os grupos</option>
          {groups.map((g) => (
            <option key={g} value={g}>
              {g}
            </option>
          ))}
        </select>
        {selectedId != null ? (
          <ListGroup>
            <ListRow title="Limpar seleção" onClick={() => onPick(null, null)} />
          </ListGroup>
        ) : null}
        <ResponsiveDataList
          aria-label="Exercícios"
          items={query.data ? shown : undefined}
          getKey={(o) => o.id}
          isLoading={query.isLoading}
          isError={query.isError}
          isOffline={!online}
          onRetry={() => void query.refetch()}
          emptyTitle="Nenhum exercício encontrado"
          renderItem={(o) => (
            <ListRow
              title={o.exercise_name || o.amazfit_name || `Exercício ${o.id}`}
              subtitle={o.primary_group ?? undefined}
              current={o.id === selectedId}
              onClick={() => onPick(o.id, o.exercise_name ?? null)}
            />
          )}
        />
      </div>
    </BottomSheet>
  );
}
