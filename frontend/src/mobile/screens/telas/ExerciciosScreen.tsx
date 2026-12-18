"use client";

import { Button, TextInput } from "@mantine/core";
import { IconSearch } from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, XAxis, YAxis } from "recharts";
import { apiFetch } from "@/lib/api";
import type { ExerciseProgressResponse } from "@/lib/analytics-types";
import { formatDateOrDash, formatFixed, formatKgFixed } from "@/lib/format";
import { buildExerciseProgressCurves, exerciseSearchTruncationNotice } from "@/lib/exercise-progress";
import { chartColors, seriesDash, useChartScheme } from "@/components/charts/chartTheme";
import {
  BottomSheet,
  ListGroup,
  ListRow,
  MOBILE_CHART_AXIS,
  MOBILE_CHART_MARGIN,
  MobileChart,
  ResponsiveDataList,
  ScreenHeader,
} from "../../ui";

type Item = ExerciseProgressResponse["items"][number];

/**
 * Exercícios (celular): progressão por exercício. Mesma query/chave do desktop
 * (`['analytics-exercise-progress', nome]`); linhas e gráficos mostram os
 * valores prontos da API, sem cálculo.
 */
export function ExerciciosScreen() {
  const [search, setSearch] = useState("Puxada");
  const [query, setQuery] = useState("Puxada");
  const scheme = useChartScheme();
  const colors = chartColors(scheme);
  const [selected, setSelected] = useState<Item | null>(null);

  const progressQuery = useQuery({
    queryKey: ["analytics-exercise-progress", query],
    queryFn: () =>
      apiFetch<ExerciseProgressResponse>(
        `/analytics/exercise-progress?name=${encodeURIComponent(query)}&days=1095`,
      ),
    enabled: query.trim().length > 0,
  });
  const items = progressQuery.data?.items;

  // Issue #188: uma curva por exercício, como o motor montou em `series`.
  const curves = useMemo(
    () => buildExerciseProgressCurves(progressQuery.data),
    [progressQuery.data],
  );

  const truncationNotice = exerciseSearchTruncationNotice(progressQuery.data);

  function handleSearch() {
    setQuery(search.trim());
  }

  return (
    <>
      <ScreenHeader
        title="Exercícios"
        subtitle="Progressão de carga, volume e RPE"
      />
      <form
        onSubmit={(e) => {
          e.preventDefault();
          handleSearch();
        }}
        style={{
          display: "flex",
          gap: 8,
          marginBottom: 16,
          alignItems: "flex-end",
        }}
      >
        <TextInput
          style={{ flex: 1 }}
          size="md"
          label="Buscar exercício"
          value={search}
          onChange={(e) => setSearch(e.currentTarget.value)}
          placeholder="Ex.: Puxada alta, Leg press"
          enterKeyHint="search"
        />
        <Button
          type="submit"
          color="mf"
          size="md"
          mih={44}
          leftSection={<IconSearch size={16} />}
        >
          Buscar
        </Button>
      </form>

      {truncationNotice ? (
        <p role="status" style={{ marginBottom: 16 }}>
          {truncationNotice}
        </p>
      ) : null}
      {items && items.length > 0 && curves === null ? (
        <p role="status" style={{ marginBottom: 16 }}>
          Gráficos indisponíveis: os dados não vieram no formato esperado (sem
          as curvas por exercício).
        </p>
      ) : null}
      {items && items.length > 0 && curves
        ? curves.map((curve) => (
            <div key={curve.key}>
              <MobileChart
                label={`${curve.name}: carga de topo e volume em kg por data`}
                summary={`${curve.name}: carga de topo e volume (kg) · ${curve.weight.length} registros`}
              >
                <LineChart data={curve.weight} margin={MOBILE_CHART_MARGIN}>
                  <CartesianGrid
                    stroke="var(--mf-hairline)"
                    strokeDasharray="4 4"
                    vertical={false}
                  />
                  <XAxis dataKey="data" {...MOBILE_CHART_AXIS} />
                  <YAxis {...MOBILE_CHART_AXIS} width={44} />
                  <Line
                    type="monotone"
                    dataKey="melhorCarga"
                    stroke={colors.primary}
                    strokeWidth={2}
                    dot={false}
                    connectNulls
                  />
                  <Line
                    type="monotone"
                    dataKey="volume"
                    stroke={colors.compare}
                    strokeDasharray={seriesDash(1, scheme)}
                    strokeWidth={2}
                    dot={false}
                    connectNulls
                  />
                </LineChart>
              </MobileChart>
              <MobileChart
                label={`${curve.name}: RPE médio por data`}
                summary={`${curve.name}: RPE médio`}
              >
                <LineChart data={curve.rpe} margin={MOBILE_CHART_MARGIN}>
                  <CartesianGrid
                    stroke="var(--mf-hairline)"
                    strokeDasharray="4 4"
                    vertical={false}
                  />
                  <XAxis dataKey="data" {...MOBILE_CHART_AXIS} />
                  <YAxis {...MOBILE_CHART_AXIS} width={32} domain={[0, 10]} />
                  <Line
                    type="monotone"
                    dataKey="rpeMedio"
                    stroke={colors.secondary}
                    strokeWidth={2}
                    dot={false}
                    connectNulls
                  />
                </LineChart>
              </MobileChart>
            </div>
          ))
        : null}

      <ResponsiveDataList
        aria-label="Progressão do exercício"
        items={items}
        getKey={(item) =>
          `${item.exercise_id ?? item.original_name}-${item.activity_id ?? item.activity_name}-${item.local_date}-${item.best_weight_kg}`
        }
        isLoading={progressQuery.isLoading}
        isError={progressQuery.isError}
        onRetry={() => void progressQuery.refetch()}
        errorTitle="Erro ao carregar progressão do exercício"
        emptyTitle="Nenhum registro encontrado para essa busca"
        renderItem={(item) => (
          <ListRow
            title={item.mapped_name || item.original_name}
            subtitle={`${formatDateOrDash(item.local_date)} · ${item.activity_name}`}
            value={
              item.best_weight_kg != null
                ? formatKgFixed(item.best_weight_kg, 1)
                : "-"
            }
            onClick={() => setSelected(item)}
          />
        )}
      />

      <BottomSheet
        opened={selected !== null}
        onClose={() => setSelected(null)}
        title={selected?.mapped_name || selected?.original_name || "Exercício"}
      >
        {selected ? (
          <ListGroup>
            <ListRow
              title="Data"
              value={formatDateOrDash(selected.local_date)}
            />
            <ListRow title="Atividade" value={selected.activity_name} />
            <ListRow
              title="Séries"
              value={String(selected.sets_count ?? "-")}
            />
            <ListRow title="Reps" value={String(selected.reps_total ?? "-")} />
            <ListRow
              title="Carga de topo"
              value={
                selected.best_weight_kg != null
                  ? formatKgFixed(selected.best_weight_kg, 1)
                  : "-"
              }
            />
            <ListRow
              title="Volume"
              value={
                selected.volume_kg != null
                  ? formatKgFixed(selected.volume_kg, 0)
                  : "-"
              }
            />
            <ListRow
              title="RPE médio"
              value={
                selected.avg_rpe != null
                  ? formatFixed(selected.avg_rpe, 1)
                  : "-"
              }
            />
            <ListRow
              title="Séries com RPE alto"
              value={String(selected.high_rpe_sets ?? 0)}
            />
          </ListGroup>
        ) : null}
      </BottomSheet>
    </>
  );
}
