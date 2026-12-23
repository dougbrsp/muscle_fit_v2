'use client';

import { Alert, Badge, Button, Card, Group, Stack, Text, Title } from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { clearPlannedTraining, diaryKeys, dismissCardioForecast, restoreCardioForecast, nutritionErrorInfo, setPlannedTraining } from '@/lib/nutrition-api';
import { ACTIVITY_BADGE_CODES, TRAINING_KCAL_NATURE_OPTIONS, nutritionLabel, nutritionNotice } from '@/lib/nutrition-constants';
import { adaptiveLabel, dashboardKeys } from '@/lib/nutrition-dashboard';
import { formatDurationMinutes, formatKcal, formatWithUnit } from '@/lib/nutrition-format';
import type { DayTraining, TrainingKcalSide } from '@/lib/nutrition-types';

const TITULO_EXTRA_PADRAO = 'Atividades do Intervals';
const SUFIXO_LIQUIDO_PADRAO = 'líquido do repouso da sessão';

/** Só prefixa "Treino " quando o slot não traz a palavra (o backend pode mandar "B", "Treino B" ou o neutro "Treino"). */
function rotuloTreino(slot?: string | null) {
  return !slot ? 'Treino' : /^treino/i.test(slot) ? slot : `Treino ${slot}`;
}

function Valor({ lado, liquido, sufixo }: { lado: TrainingKcalSide; liquido?: number | null; sufixo: string }) {
  return (
    <Stack gap={0}>
      <Text size="xs" c="dimmed">
        {nutritionLabel(TRAINING_KCAL_NATURE_OPTIONS, lado.kcal_nature)}
      </Text>
      <Group gap={6}>
        <Text size="sm" fw={700} c="var(--mf-ink)">
          {formatKcal(lado.value.kcal)}
        </Text>
        {lado.is_used && (
          <Badge size="xs" color="mf" variant="light">
            prioridade do motor
          </Badge>
        )}
      </Group>
      {lado.is_used && liquido != null && (
        <Text size="xs" c="dimmed" data-testid="treino-usado-liquido">
          {`usado: ${formatKcal(liquido)} (${sufixo})`}
        </Text>
      )}
    </Stack>
  );
}

/**
 * Treino previsto de hoje (#385 L95a): slot, minutos e kcal vêm prontos do backend; a tela só marca/desfaz e mostra.
 * Montado só quando há oferta ou retrato, para não exigir o QueryClient nos usos sem previsto.
 */
function PlannedTrainingSection({ date, training }: { date: string; training: DayTraining }) {
  const qc = useQueryClient();
  const previsto = training.planned_training;
  const oferta = training.planned_training_offer;
  const mutation = useMutation({
    mutationFn: () => (previsto ? clearPlannedTraining(date) : setPlannedTraining(date)),
    onSuccess: () =>
      Promise.all([qc.invalidateQueries({ queryKey: diaryKeys.all }), qc.invalidateQueries({ queryKey: dashboardKeys.all })]),
  });
  const minutos = (valor: number | null | undefined) => `~${formatWithUnit(valor, 'min', 0)}`;
  return (
    <Stack gap={6} data-testid="treino-previsto">
      {previsto ? (
        <Group gap="xs" wrap="wrap">
          <Text size="sm" c="var(--mf-ink)">
            {`${rotuloTreino(previsto.slot)} previsto: ${minutos(previsto.minutes)}${previsto.kcal != null ? `, ${formatKcal(previsto.kcal)}` : ''}`}
          </Text>
          <Badge size="xs" color="yellow" variant="light">
            previsto
          </Badge>
          {previsto.source === 'button' ? (
            <Button size="compact-xs" variant="subtle" onClick={() => mutation.mutate()} loading={mutation.isPending}>
              Desfazer
            </Button>
          ) : (
            <Text size="xs" c="dimmed">
              treino iniciado no app
            </Text>
          )}
        </Group>
      ) : oferta?.available ? (
        <Button size="xs" variant="light" onClick={() => mutation.mutate()} loading={mutation.isPending}>
          {`Vou treinar hoje (${rotuloTreino(oferta.slot)}, ${minutos(oferta.minutes)})`}
        </Button>
      ) : oferta?.message ? (
        <Text size="xs" c="dimmed" data-testid="treino-previsto-indisponivel">
          {oferta.message}
        </Text>
      ) : null}
      {mutation.isError && (
        <Alert color="red" icon={<IconAlertTriangle size={16} />} role="alert" data-testid="treino-previsto-erro">
          {nutritionErrorInfo(mutation.error, 'Não foi possível atualizar o treino previsto.').message}
        </Alert>
      )}
    </Stack>
  );
}

/** Dispensa/restaura a previsão de cardio de hoje (#606); o backend recalcula a meta e o gasto. */
function CardioForecastAction({ date, dismissed, userId }: { date: string; dismissed: boolean; userId?: number }) {
  const qc = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => (dismissed ? restoreCardioForecast(date, userId) : dismissCardioForecast(date, userId)),
    onSuccess: () =>
      Promise.all([qc.invalidateQueries({ queryKey: diaryKeys.all }), qc.invalidateQueries({ queryKey: dashboardKeys.all })]),
  });
  return (
    <Stack gap={6} data-testid="previsao-cardio">
      <Button size="compact-xs" variant="subtle" onClick={() => mutation.mutate()} loading={mutation.isPending} style={{ alignSelf: 'flex-start' }}>
        {dismissed ? 'Restaurar previsão' : 'Dispensar previsão de cardio de hoje'}
      </Button>
      {mutation.isError && (
        <Alert color="red" icon={<IconAlertTriangle size={16} />} role="alert" data-testid="previsao-cardio-erro">
          {nutritionErrorInfo(mutation.error, 'Não foi possível atualizar a previsão de cardio.').message}
        </Alert>
      )}
    </Stack>
  );
}

/**
 * kcal do treino do dia: "informado × estimado". A informada vem das sessões
 * (com a proveniência manual × Intervals do dono `calories_source`); a
 * estimativa por MET e qual das duas o motor usa vêm prontas
 * (`energy_expenditure.compare_training_kcal`). A tela só exibe.
 */
export function TrainingKcalRow({ training, date, cardioForecastDismissed, userId }: { training: DayTraining; date?: string; cardioForecastDismissed?: boolean; userId?: number }) {
  const extra = training.extra_activity;
  const temExtra = extra !== undefined && extra.kcal > 0;
  // Sem duplicar: a atividade que já aparece em `extra_activity` (mesmo id) fica só lá, com o detalhe do líquido.
  const idsExtra = new Set((extra?.items ?? []).map((i) => (i.activity_id != null ? String(i.activity_id) : '')));
  const realizadas = (training.realized_imported_activities ?? []).filter((a) => !(temExtra && idsExtra.has(String(a.id))));
  const temRealizada = (training.realized_imported_activities ?? []).length > 0;
  const soCardio = (temExtra || temRealizada) && !training.is_training_day;
  const total = training.activity_kcal;
  const tituloExtra = training.labels?.activities_title ?? TITULO_EXTRA_PADRAO;
  const sufixo = training.labels?.net_suffix ?? SUFIXO_LIQUIDO_PADRAO;
  return (
    <Card withBorder radius="md" bg="var(--mf-surface)">
      <Stack gap="xs">
        <Title order={4} c="var(--mf-ink)">
          {soCardio ? 'Atividades do dia' : 'Treino do dia'}
        </Title>
        {date && (training.planned_training || training.planned_training_offer) && (
          <PlannedTrainingSection date={date} training={training} />
        )}
        {date && cardioForecastDismissed !== undefined && <CardioForecastAction date={date} dismissed={cardioForecastDismissed} userId={userId} />}
        {training.tdee_basis_note && (
          <Text size="sm" c="yellow" data-testid="gasto-fallback" role="status">
            {training.tdee_basis_note}
          </Text>
        )}
        {training.late_activity && (
          <Text size="xs" c="dimmed" data-testid="atividade-tardia">
            {training.late_activity.label}
          </Text>
        )}
        {temExtra && total && (
          <Text size="sm" fw={600} c="var(--mf-ink)" data-testid="gasto-atividade">
            {soCardio
              ? `${tituloExtra} ${formatKcal(total.extra_kcal)}`
              : total.training_kcal != null && total.total_kcal != null
                ? `Treino ${formatKcal(total.training_kcal)} + ${tituloExtra} ${formatKcal(total.extra_kcal)} = ${formatKcal(total.total_kcal)}`
                : `${tituloExtra} ${formatKcal(total.extra_kcal)}`}
          </Text>
        )}
        {temExtra &&
          extra.items.map((item, i) => {
            const excluida = item.excluded_reason != null;
            const desconto = item.resting_discount_kcal ?? 0;
            return (
              <Group key={`${item.label}-${i}`} gap="xs" wrap="wrap" data-testid="extra-item" opacity={excluida ? 0.55 : 1}>
                <Text size="sm" c="var(--mf-ink-2)" td={excluida ? 'line-through' : undefined}>
                  {item.label ?? 'Atividade'} · {formatKcal(item.net_kcal ?? item.calories_kcal)}
                </Text>
                {!excluida && desconto > 0 && (
                  <Text size="xs" c="dimmed">
                    {`bruto ${formatKcal(item.gross_kcal ?? item.calories_kcal)} − repouso ${formatKcal(desconto)}`}
                  </Text>
                )}
                {!excluida && item.correction?.action === ACTIVITY_BADGE_CODES.kcalManual && (
                  <Badge size="xs" color="blue" variant="outline" data-testid="extra-manual">
                    {adaptiveLabel('activity_kcal_classification', ACTIVITY_BADGE_CODES.kcalManual)}
                  </Badge>
                )}
                {!excluida && item.step_session && training.labels?.step_session && (
                  <Text size="xs" c="dimmed" data-testid="extra-passos">
                    {`${training.labels.step_session.activity_net} ${formatKcal(item.step_session.activity_net_kcal)} − ${training.labels.step_session.steps_credit} ${formatKcal(item.step_session.steps_credit_kcal)} (${training.labels.step_session.steps} ${formatWithUnit(item.step_session.steps, '', 0).trim()}${item.step_session.steps_estimated ? ` · ${training.labels.step_session.steps_estimated}` : ''}) = ${training.labels.step_session.extra} ${formatKcal(item.step_session.extra_kcal)}`}
                  </Text>
                )}
                {item.strength_model && (
                  <Text size="xs" c="dimmed" data-testid="extra-modelo-forca">
                    {item.strength_model.label}
                  </Text>
                )}
                {excluida && (
                  <Text size="xs" c="dimmed" data-testid="extra-excluida">
                    {`não somada: ${training.labels?.excluded_reasons?.[item.excluded_reason!] ?? item.excluded_reason}`}
                  </Text>
                )}
              </Group>
            );
          })}
        {training.training_block && (training.training_block.resting_discount_kcal ?? 0) > 0 && (
          <Text size="xs" c="dimmed" data-testid="treino-desconto">
            {`Treino: bruto ${formatKcal(training.training_block.gross_kcal ?? null)} − repouso ${formatKcal(training.training_block.resting_discount_kcal ?? null)} = ${formatKcal(training.training_block.kcal ?? null)} (${sufixo})`}
          </Text>
        )}
        {!training.training_known && (
          <Text size="sm" c="dimmed">
            {nutritionNotice('training_unknown_future_day')}
          </Text>
        )}
        {training.training_known && !training.is_training_day && !temExtra && !temRealizada && (
          <Text size="sm" c="dimmed">
            Nenhum treino concluído neste dia.
          </Text>
        )}
        {realizadas.map((a) => (
          <Group key={`realizada-${a.id}`} gap="xs" wrap="wrap" data-testid="realizada-importada">
            <Text size="sm" c="var(--mf-ink)">
              {a.name ?? 'Atividade'}
            </Text>
            <Text size="sm" c="var(--mf-ink-2)">
              {`${a.start.slice(11, 16)} · ${formatWithUnit(a.duration_minutes, 'min', 0)} · ${formatKcal(a.kcal)}`}
            </Text>
            <Badge size="xs" variant="outline" color="gray">
              Intervals
            </Badge>
          </Group>
        ))}
        {training.sessions.map((sessao) => (
          <Group key={sessao.id} gap="xs" wrap="wrap">
            <Text size="sm" c="var(--mf-ink)">
              {sessao.name ?? 'Treino'}
            </Text>
            <Text size="sm" c="var(--mf-ink-2)">
              {formatDurationMinutes(sessao.duration_seconds)} · {formatKcal(sessao.calories_kcal)}
            </Text>
            {sessao.calories_source_label && (
              <Badge size="xs" variant="outline" color="gray">
                {sessao.calories_source_label}
              </Badge>
            )}
          </Group>
        ))}
        {training.comparison && (
          <Group gap="xl" wrap="wrap">
            {training.comparison.sides.map((lado) => (
              <Valor key={lado.kcal_nature} lado={lado} liquido={training.comparison?.used_net_kcal} sufixo={sufixo} />
            ))}
          </Group>
        )}
        {training.comparison?.strength_model && (
          <Text size="xs" c="dimmed" data-testid="treino-modelo-forca">
            {training.comparison.strength_model.label}
          </Text>
        )}
        {training.comparison?.partial && (
          <Text size="sm" c="var(--mf-ink-2)" data-testid="treino-parcial">
            {`Usado pelo motor: ${formatKcal(training.comparison.used_net_kcal ?? training.comparison.used.kcal)}${training.comparison.partial_label ? ` (${training.comparison.partial_label})` : ''}.`}
          </Text>
        )}
      </Stack>
    </Card>
  );
}
