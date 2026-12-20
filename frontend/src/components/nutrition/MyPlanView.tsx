'use client';

import { Alert, Card, SimpleGrid, Stack, Text, Title } from '@mantine/core';
import { IconAlertTriangle, IconInfoCircle } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { NutritionLimitations } from './NutritionLimitations';
import { GoalCard } from './PlanPreview';
import { PlanSummary } from './PlanSummary';
import { SubjectCard } from './SubjectCard';
import { WeekTargetsTable } from './WeekTargetsTable';
import { diaryKeys, fetchMyNutritionPlan, fetchNutritionDay, isNoPublishedPlan, nutritionErrorInfo, nutritionKeys } from '@/lib/nutrition-api';
import { formatGrams, formatKcal } from '@/lib/nutrition-format';
import type { NutritionDayTarget, NutritionMyPlan } from '@/lib/nutrition-types';

export const STAGE_BEFORE_BALANCE_AND_CYCLE = 'Alvo antes do equilíbrio semanal e do ciclo de carboidratos';

const MACROS = ['kcal', 'protein_g', 'carbs_g', 'fat_g'] as const;

/** Só igualdade entre números prontos da API: o rótulo de estágio aparece quando o do plano difere da meta final. */
export function differsFromFinal(plan: NutritionDayTarget, final: NutritionDayTarget): boolean {
  return MACROS.some((k) => plan[k] !== final[k]);
}

function MacroLine({ t }: { t: NutritionDayTarget }) {
  return (
    <>
      Proteína {formatGrams(t.protein_g)} · Carboidrato {formatGrams(t.carbs_g)} · Gordura {formatGrams(t.fat_g)}
    </>
  );
}

/** O próprio plano vigente, só leitura (`GET /nutrition/me/plan`). */
export function MyPlanView() {
  const myPlanQuery = useQuery({ queryKey: nutritionKeys.myPlan, queryFn: fetchMyNutritionPlan, retry: false });

  if (myPlanQuery.isLoading) {
    return <Text c="var(--mf-ink-2)">Carregando...</Text>;
  }
  if (myPlanQuery.isError) {
    if (isNoPublishedPlan(myPlanQuery.error)) {
      return (
        <Alert color="blue" icon={<IconInfoCircle size={16} />} radius="md">
          Você ainda não tem um plano nutricional publicado. Crie o seu abaixo, confira o preview e publique.
        </Alert>
      );
    }
    return (
      <Alert color="red" icon={<IconAlertTriangle size={16} />}>
        {nutritionErrorInfo(myPlanQuery.error, 'Não foi possível carregar o seu plano.').message}
      </Alert>
    );
  }
  const dados = myPlanQuery.data;
  if (!dados) return null;
  return <MyPlanContent dados={dados} />;
}

function MyPlanContent({ dados }: { dados: NutritionMyPlan }) {
  const hoje = dados.today_target;
  // Meta final do dia: a mesma fonte do diário (`GET /nutrition/days/{hoje}`), com a mesma query key (cache compartilhado).
  const dayQuery = useQuery({
    queryKey: diaryKeys.day(dados.today),
    queryFn: () => fetchNutritionDay(dados.today),
    enabled: hoje != null,
    retry: false,
  });
  const final = dayQuery.data?.target ?? null;
  const diverge = hoje != null && (final ? differsFromFinal(hoje, final) : dayQuery.isError);

  return (
    <Stack gap="md">
      <NutritionLimitations
        items={dados.missing}
        title="Faltam dados no seu perfil para calcular a meta"
        tone="error"
      />
      <SimpleGrid cols={{ base: 1, md: 3 }} spacing="md">
        <PlanSummary plan={dados.plan} goal={dados.goal} title="Seu plano" energy={dados.energy} />
        <SubjectCard subject={dados.subject} title="Você hoje" />
        <Stack gap="md">
          <Card withBorder radius="md" bg="var(--mf-surface)">
            <Stack gap={4}>
              <Title order={4} c="var(--mf-ink)">
                Meta de hoje
              </Title>
              {hoje ? (
                <>
                  {dayQuery.isLoading ? (
                    <Text size="sm" c="var(--mf-ink-2)">
                      Carregando a meta final...
                    </Text>
                  ) : (
                    <>
                      <Text size="xl" fw={700} c="var(--mf-ink)" data-testid="meta-final-hoje">
                        {formatKcal((final ?? hoje).kcal)}
                      </Text>
                      <Text size="sm" c="var(--mf-ink-2)">
                        <MacroLine t={final ?? hoje} />
                      </Text>
                      {final && <Text size="xs" c="var(--mf-ink-2)">Meta final do dia, a mesma do diário.</Text>}
                      {diverge && (
                        <Text size="xs" c="var(--mf-ink-2)" data-testid="meta-estagio-hoje">
                          {STAGE_BEFORE_BALANCE_AND_CYCLE}: {formatKcal(hoje.kcal)} · <MacroLine t={hoje} />
                          {!final && ' (meta final indisponível agora)'}
                        </Text>
                      )}
                    </>
                  )}
                </>
              ) : (
                <Text size="sm" c="dimmed">
                  Sem meta para hoje.
                </Text>
              )}
            </Stack>
          </Card>
          <GoalCard goal={dados.goal} />
        </Stack>
      </SimpleGrid>
      <Title order={4} c="var(--mf-ink)">
        Semana atual
      </Title>
      <WeekTargetsTable rows={dados.week} today={dados.today} stageLabel={diverge ? STAGE_BEFORE_BALANCE_AND_CYCLE : undefined} />
    </Stack>
  );
}
