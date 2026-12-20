'use client';

import { Alert, Button, Group, SimpleGrid, Stack, Text, Title } from '@mantine/core';
import { IconAlertTriangle, IconBolt, IconCamera, IconPlus, IconSparkles } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { CheckinCard } from '@/components/nutrition/CheckinCard';
import { DayHeader } from '@/components/nutrition/DayHeader';
import { MealEditor } from '@/components/nutrition/MealEditor';
import { MealList } from '@/components/nutrition/MealList';
import { MealParseModal } from '@/components/nutrition/MealParseModal';
import { QuickEntryDialog } from '@/components/nutrition/QuickEntryDialog';
import { TotalsBadges, TotalsLine } from '@/components/nutrition/MealCard';
import { NutritionSubnav } from '@/components/nutrition/NutritionSubnav';
import { TargetVsIntakeCard } from '@/components/nutrition/TargetVsIntakeCard';
import { DayClosureControl } from '@/components/nutrition/DayClosureControl';
import { DayEnergySection } from '@/components/nutrition/DayEnergySection';
import { TrainingKcalRow } from '@/components/nutrition/TrainingKcalRow';
import { DayNotesInput } from '@/components/nutrition/DayNotesInput';
import { WeekStrip } from '@/components/nutrition/WeekStrip';
import { apiFetch } from '@/lib/api';
import type { SessionUser } from '@/lib/auth';
import { useIaControls } from '@/lib/screen-permissions';
import { dashboardKeys } from '@/lib/nutrition-dashboard';
import { deleteMeal, diaryKeys, fetchNutritionDay, lastMealTimeKey, fetchNutritionWeek, nutritionErrorInfo } from '@/lib/nutrition-api';
import type { MealEditorForm } from '@/lib/nutrition-meal-form';
import type { Meal } from '@/lib/nutrition-types';

async function fetchCurrentUser(): Promise<SessionUser> {
  return apiFetch<SessionUser>('/auth/me');
}

type Editing = { mode: 'new' } | { mode: 'edit'; meal: Meal } | { mode: 'parsed'; form: MealEditorForm } | null;

/**
 * `/nutricao` — diário de refeições (Lote L4). Sempre do usuário logado, mesmo para
 * admin e personal trainer: escolher aluno só existe na montagem do plano. Meta do dia, totais, balanço, semana e kcal do treino vêm prontos da
 * API (motor `domain/nutrition`); o preview da refeição é uma chamada (E9). A
 * refeição também pode ser descrita em texto (L5b) ou fotografada (L10) para a IA ler (`MealParseModal`):
 * o editor abre com os itens propostos para a pessoa confirmar. A tela só exibe.
 */
export function NutricaoClient() {
  const qc = useQueryClient();
  const [date, setDate] = useState<string | null>(null);
  const [anchor, setAnchor] = useState<string | null>(null);
  const [editing, setEditing] = useState<Editing>(null);
  const ia = useIaControls();
  const [lendo, setLendo] = useState(false);
  const [lancando, setLancando] = useState(false);
  // Fica com o último modo depois de fechar: o título não pisca na animação de saída.
  const [modoLeitura, setModoLeitura] = useState<'text' | 'photo'>('text');

  const currentUserQuery = useQuery({ queryKey: ['current-user'], queryFn: fetchCurrentUser, staleTime: 60_000, retry: false });

  const weekQuery = useQuery({
    queryKey: diaryKeys.week(anchor),
    queryFn: () => fetchNutritionWeek(anchor),
    enabled: currentUserQuery.isSuccess,
    retry: false,
  });
  // Primeira carga: o dia aberto é o "hoje" do ALUNO, como a API o calcula (fuso do perfil).
  useEffect(() => {
    if (date === null && weekQuery.data) setDate(weekQuery.data.today);
  }, [date, weekQuery.data]);

  const dayQuery = useQuery({
    queryKey: diaryKeys.day(date ?? ''),
    queryFn: () => fetchNutritionDay(date as string),
    enabled: date !== null && currentUserQuery.isSuccess,
    retry: false,
  });

  // Registrar, editar ou apagar refeição muda o diário (inclui o card de hoje, sob `diaryKeys.all`) e o painel.
  const invalidarDiario = () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: diaryKeys.all }),
      qc.invalidateQueries({ queryKey: dashboardKeys.all }),
      qc.invalidateQueries({ queryKey: lastMealTimeKey }),
    ]);

  const remover = useMutation({
    mutationFn: (meal: Meal) => deleteMeal(meal.id),
    onSuccess: () => invalidarDiario(),
  });

  function abrirLeitura(modo: 'text' | 'photo') {
    setModoLeitura(modo);
    setLendo(true);
  }

  function trocarDia(novo: string) {
    setDate(novo);
    setAnchor(novo);
    setEditing(null);
  }

  async function atualizar() {
    await invalidarDiario();
  }

  const dia = dayQuery.data;
  const erroDia = dayQuery.isError ? nutritionErrorInfo(dayQuery.error, 'Não foi possível carregar o diário.') : null;
  const erroSemana = weekQuery.isError ? nutritionErrorInfo(weekQuery.error, 'Não foi possível carregar a semana.') : null;

  return (
    <Stack gap="xl">
      <Stack gap="xs">
        <NutritionSubnav active="/nutricao" />
        <Title order={1} c="var(--mf-ink)">
          Diário
        </Title>
        <Text c="var(--mf-ink-2)" size="md">
          Registre as refeições com alimentos do catálogo, por foto do prato ou descrevendo para a IA ler. A meta do dia, os
          totais e a semana são calculados pelo motor de nutrição.
        </Text>
      </Stack>

      {currentUserQuery.isLoading && <Text c="var(--mf-ink-2)">Carregando...</Text>}
      {currentUserQuery.isSuccess && (
        <>
          <CheckinCard />
          <DayHeader
            date={date}
            today={weekQuery.data?.today ?? dia?.today ?? null}
            onDateChange={trocarDia}
            priority={dia?.target}
          />
          {erroSemana && (
            <Alert color="red" icon={<IconAlertTriangle size={16} />}>
              {erroSemana.message}
            </Alert>
          )}
          <WeekStrip
            week={weekQuery.data}
            selected={date}
            onSelect={(novo) => {
              setDate(novo);
              setEditing(null);
            }}
            onWeekChange={(novo) => setAnchor(novo)}
          />
          {erroDia && (
            <Alert color="red" icon={<IconAlertTriangle size={16} />}>
              {erroDia.message}
            </Alert>
          )}
          {date !== null && dayQuery.isLoading && <Text c="var(--mf-ink-2)">Carregando o dia...</Text>}
          {dia && date !== null && (
            <Stack gap="lg">
              <SimpleGrid cols={{ base: 1, md: 2 }} spacing="md">
                <TargetVsIntakeCard day={dia} />
                <Stack gap="md">
                  <TrainingKcalRow training={dia.training} date={date} cardioForecastDismissed={dia.cardio_forecast_dismissed} />
                  <DayClosureControl
                    date={date}
                    today={weekQuery.data?.today ?? dia.today ?? null}
                    closure={dia.closure}
                    completenessSource={dia.completeness_source}
                  />
                  <DayEnergySection detail={dia.energy_detail} />
                  <DayNotesInput key={date} date={date} dayLog={dia.day_log} onSaved={atualizar} />
                </Stack>
              </SimpleGrid>

              <Stack gap="sm">
                <Group justify="space-between" wrap="wrap">
                  <Group gap="xs">
                    <Title order={3} c="var(--mf-ink)">
                      Refeições
                    </Title>
                    {dia.totals && <TotalsBadges totals={dia.totals} items={dia.meals.flatMap((meal) => meal.items)} />}
                  </Group>
                  {editing === null && (
                    <Group gap="xs">
                      {ia.canNutricao && (
                        <Button variant="light" color="mf" leftSection={<IconCamera size={16} />} onClick={() => abrirLeitura('photo')}>
                          Foto do prato
                        </Button>
                      )}
                      {ia.canNutricao && (
                        <Button variant="light" color="mf" leftSection={<IconSparkles size={16} />} onClick={() => abrirLeitura('text')}>
                          Descrever com IA
                        </Button>
                      )}
                      <Button variant="light" color="mf" leftSection={<IconBolt size={16} />} onClick={() => setLancando(true)}>
                        Lançamento rápido
                      </Button>
                      <Button color="mf" leftSection={<IconPlus size={16} />} onClick={() => setEditing({ mode: 'new' })}>
                        Adicionar refeição
                      </Button>
                    </Group>
                  )}
                </Group>
                {dia.totals && <TotalsLine totals={dia.totals} />}
                {ia.canNutricao && (
                  <MealParseModal
                    opened={lendo}
                    mode={modoLeitura}
                    onClose={() => setLendo(false)}
                    date={date}
                    onParsed={(form) => {
                      setLendo(false);
                      // Nunca por cima de um formulário aberto: a pessoa perderia o que digitou.
                      setEditing((atual) => atual ?? { mode: 'parsed', form });
                    }}
                  />
                )}
                <QuickEntryDialog
                  opened={lancando}
                  onClose={() => setLancando(false)}
                  date={date}
                  today={weekQuery.data?.today ?? dia.today ?? null}
                  onSaved={async () => {
                    setLancando(false);
                    await atualizar();
                  }}
                />
                {editing && (
                  <MealEditor
                    key={
                      editing.mode === 'new'
                        ? `nova-${date}`
                        : editing.mode === 'parsed'
                          ? `ia-${editing.form.ai?.job_id ?? date}`
                          : `editar-${editing.meal.id}`
                    }
                    date={date}
                    meal={editing.mode === 'edit' ? editing.meal : null}
                    initialForm={editing.mode === 'parsed' ? editing.form : null}
                    onSaved={async () => {
                      setEditing(null);
                      await atualizar();
                    }}
                    onCancel={() => setEditing(null)}
                  />
                )}
                {remover.isError && (
                  <Alert color="red" icon={<IconAlertTriangle size={16} />}>
                    {nutritionErrorInfo(remover.error, 'Não foi possível excluir a refeição.').message}
                  </Alert>
                )}
                <MealList
                  meals={dia.meals}
                  onEdit={(meal) => setEditing({ mode: 'edit', meal })}
                  onDelete={(meal) => remover.mutate(meal)}
                  deletingId={remover.isPending ? (remover.variables?.id ?? null) : null}
                />
              </Stack>
            </Stack>
          )}
        </>
      )}
    </Stack>
  );
}
