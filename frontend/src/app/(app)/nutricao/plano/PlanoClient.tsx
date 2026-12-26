'use client';

import { Alert, Button, Group, Paper, Stack, Switch, Text, Title } from '@mantine/core';
import { IconAlertTriangle, IconPlus } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { CheckinDayField } from '@/components/nutrition/CheckinDayField';
import { ExpenditureCheckCard } from '@/components/nutrition/ExpenditureCheckCard';
import { MyPlanView } from '@/components/nutrition/MyPlanView';
import { NutritionLimitations } from '@/components/nutrition/NutritionLimitations';
import { NutritionSubnav } from '@/components/nutrition/NutritionSubnav';
import { PhasePeriodsCard } from '@/components/nutrition/PhasePeriodsCard';
import { PlanForm } from '@/components/nutrition/PlanForm';
import { PlanHistory } from '@/components/nutrition/PlanHistory';
import { PlanPreview } from '@/components/nutrition/PlanPreview';
import { PlanSummary } from '@/components/nutrition/PlanSummary';
import { UserPicker } from '@/components/nutrition/UserPicker';
import { planoInicial } from '@/lib/nutrition-plan-user';
import { apiFetch } from '@/lib/api';
import type { SessionUser } from '@/lib/auth';
import { planoNutricionalControls } from '@/lib/screen-permissions';
import {
  archiveNutritionPlan,
  deleteNutritionPlan,
  fetchNutritionPlans,
  nutritionErrorInfo,
  nutritionKeys,
  planPreviewQuery,
  refreshExpenditureCheck,
} from '@/lib/nutrition-api';
import { targetsChangedKeys } from '@/lib/nutrition-plan-form';
import type { NutritionLimitation, NutritionPlan, NutritionPlanSaved } from '@/lib/nutrition-types';
import { usePresentationSlot } from '@/lib/presentation-slots';

async function fetchCurrentUser(): Promise<SessionUser> {
  return apiFetch<SessionUser>('/auth/me');
}

/** Card Plano do selecionado; a confiança do adaptativo vem do retrato (`target.energy`) da MESMA prévia que a tela mostra abaixo. */
function SelectedPlanSummary({ plan }: { plan: NutritionPlan }) {
  const previewQuery = useQuery(planPreviewQuery(plan));
  return <PlanSummary plan={plan} energy={previewQuery.data?.target.energy ?? null} activityFactorLabel={previewQuery.data?.target.tdee.activity_factor_label ?? null} activityFactorSource={previewQuery.data?.target.tdee.activity_factor_source ?? null} neatLabel={previewQuery.data?.target.tdee.neat_label ?? null} />;
}

type Editing = { mode: 'new' } | { mode: 'edit'; plan: NutritionPlan } | null;

/**
 * Cria/edita o rascunho, vê o preview e publica. Admin/PT escolhem o usuário; o usuário comum
 * opera o próprio plano (`fixedUserId`, D2). O acesso é decidido pela API.
 */
function PlanManager({
  fixedUserId,
  initialUser,
  studentsOnly = false,
}: {
  fixedUserId?: number;
  initialUser?: { id: number; label: string };
  studentsOnly?: boolean;
}) {
  const qc = useQueryClient();
  const PrimaryAction = usePresentationSlot('primaryAction');
  const [userId, setUserId] = useState<number | null>(fixedUserId ?? initialUser?.id ?? null);
  const [warnings, setWarnings] = useState<NutritionLimitation[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [editing, setEditing] = useState<Editing>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [showArchived, setShowArchived] = useState(false);

  const plansQuery = useQuery({
    queryKey: nutritionKeys.plansList(userId ?? 0, showArchived),
    queryFn: () => fetchNutritionPlans(userId as number, showArchived),
    enabled: userId !== null,
    retry: false,
  });

  const archiveMutation = useMutation({
    mutationFn: ({ plan, archive }: { plan: NutritionPlan; archive: boolean }) => archiveNutritionPlan(plan.id, archive),
    onSuccess: async (_resultado, { plan, archive }) => {
      // Arquivado some da lista padrão: se estava aberto, fecha o resumo.
      if (archive && !showArchived && selectedId === plan.id) setSelectedId(null);
      setNotice(archive ? 'Plano arquivado.' : 'Plano desarquivado.');
      await qc.invalidateQueries({ queryKey: nutritionKeys.plans(plan.user_id) });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (plan: NutritionPlan) => deleteNutritionPlan(plan.id),
    onSuccess: async (_resultado, plan) => {
      if (selectedId === plan.id) setSelectedId(null);
      setWarnings([]);
      setNotice('Rascunho excluído.');
      await qc.invalidateQueries({ queryKey: nutritionKeys.plans(plan.user_id) });
    },
  });

  function chooseUser(id: number | null) {
    setUserId(id);
    setSelectedId(null);
    setEditing(null);
    setNotice(null);
    setWarnings([]);
  }

  async function afterSave(plan: NutritionPlanSaved) {
    setEditing(null);
    setSelectedId(plan.id);
    setWarnings(plan.warnings ?? []);
    setNotice('Rascunho salvo. Confira o preview antes de publicar.');
    refreshExpenditureCheck(qc);
    await qc.invalidateQueries({ queryKey: nutritionKeys.preview(plan.id) });
    await qc.invalidateQueries({ queryKey: nutritionKeys.plans(plan.user_id) });
  }

  const plans = plansQuery.data?.items ?? [];
  const selected = plans.find((plan) => plan.id === selectedId) ?? null;
  // A vigente que a tela mostra: vai na publicação (concorrência otimista, 409 se mudou).
  const currentPlan = plans.find((plan) => plan.state === 'current') ?? null;

  return (
    <Stack gap="lg">
      <Group justify="space-between" align="flex-end" wrap="wrap">
        {fixedUserId === undefined ? <UserPicker value={userId} onChange={chooseUser} initial={initialUser} source={studentsOnly ? 'students' : 'all'} /> : <span />}
        {userId !== null &&
          (PrimaryAction ? (
            editing !== null ? null : (
            <PrimaryAction
              label="Novo rascunho"
              onClick={() => {
                setEditing({ mode: 'new' });
                setNotice(null);
                setWarnings([]);
              }}
            />
            )
          ) : (
            <Button
              color="mf"
              leftSection={<IconPlus size={16} />}
              onClick={() => {
                setEditing({ mode: 'new' });
                setNotice(null);
                setWarnings([]);
              }}
            >
              Novo rascunho
            </Button>
          ))}
      </Group>

      {userId !== null && <CheckinDayField key={`checkin-${userId}`} userId={userId} />}
      {userId !== null && <PhasePeriodsCard key={`periodos-${userId}`} userId={userId} />}

      {notice && (
        <Text size="sm" c="green">
          {notice}
        </Text>
      )}
      <NutritionLimitations items={warnings} title="Avisos do motor sobre as gramas (o rascunho foi salvo)" />
      {archiveMutation.isError && (
        <Alert color="red" icon={<IconAlertTriangle size={16} />}>
          {nutritionErrorInfo(archiveMutation.error, 'Não foi possível arquivar o plano.').message}
        </Alert>
      )}
      {deleteMutation.isError && (
        <Alert color="red" icon={<IconAlertTriangle size={16} />}>
          {nutritionErrorInfo(deleteMutation.error, 'Não foi possível excluir o rascunho.').message}
        </Alert>
      )}

      {userId !== null && plansQuery.isLoading && <Text c="var(--mf-ink-2)">Carregando...</Text>}
      {plansQuery.isError && (
        <Alert color="red" icon={<IconAlertTriangle size={16} />}>
          {nutritionErrorInfo(plansQuery.error, 'Não foi possível carregar os planos.').message}
        </Alert>
      )}

      {editing && userId !== null && (
        <Paper withBorder radius="md" p="md" bg="var(--mf-card)">
          <Stack gap="sm">
            <Title order={3} c="var(--mf-ink)">
              {editing.mode === 'new' ? 'Novo rascunho' : 'Editar rascunho'}
            </Title>
            <PlanForm
              key={editing.mode === 'new' ? 'novo' : editing.plan.id}
              userId={userId}
              plan={editing.mode === 'edit' ? editing.plan : null}
              inheritedMaintenanceAdjust={plans.find((plano) => plano.state === 'current')?.maintenance_kcal_adjust ?? null}
              onSaved={afterSave}
              onCancel={() => setEditing(null)}
            />
          </Stack>
        </Paper>
      )}

      {plansQuery.isSuccess && (
        <Stack gap="xs">
          <Title order={3} c="var(--mf-ink)">
            {fixedUserId === undefined
              ? `Planos de ${plansQuery.data.user.full_name || plansQuery.data.user.username}`
              : 'Seus planos'}
          </Title>
          <Switch
            size="sm"
            label="Mostrar arquivados"
            checked={showArchived}
            onChange={(event) => setShowArchived(event.currentTarget.checked)}
            data-testid="show-archived-plans"
          />
          <PlanHistory
            plans={plans}
            selectedId={selectedId}
            onSelect={(plan) => {
              setSelectedId(plan.id);
              setNotice(null);
              setWarnings([]);
            }}
            onEdit={(plan) => {
              setEditing({ mode: 'edit', plan });
              setNotice(null);
              setWarnings([]);
            }}
            onDelete={(plan) => deleteMutation.mutate(plan)}
            deletingId={deleteMutation.isPending ? (deleteMutation.variables?.id ?? null) : null}
            onArchive={(plan) => archiveMutation.mutate({ plan, archive: true })}
            onUnarchive={(plan) => archiveMutation.mutate({ plan, archive: false })}
            archivingId={archiveMutation.isPending ? (archiveMutation.variables?.plan.id ?? null) : null}
          />
        </Stack>
      )}

      {selected && (
        <Stack gap="md">
          <SelectedPlanSummary plan={selected} />
          <PlanPreview
            plan={selected}
            currentPlan={currentPlan ? { id: currentPlan.id, updated_at: currentPlan.updated_at } : null}
            onConflict={() => qc.invalidateQueries({ queryKey: nutritionKeys.plans(selected.user_id) })}
            onPublished={async (result) => {
              setSelectedId(result.plan.id);
              setWarnings([]);
              setNotice(`Plano publicado. ${result.targets.length} meta(s) diária(s) calculada(s) a partir de hoje.`);
              refreshExpenditureCheck(qc);
              await qc.invalidateQueries({ queryKey: nutritionKeys.plans(result.plan.user_id) });
              // O plano em vigor e o diário já lidos mostram as metas antigas: força a releitura.
              await Promise.all(targetsChangedKeys().map((queryKey) => qc.invalidateQueries({ queryKey })));
            }}
          />
        </Stack>
      )}

      {/* No fim: carrega à parte (rota lenta) e não empurra o resto quando chega ou não se aplica. */}
      {userId !== null && <ExpenditureCheckCard userId={userId} />}
    </Stack>
  );
}

/**
 * `/nutricao/plano` — plano nutricional. Cada usuário cria, edita e publica o próprio plano
 * (N2, D2); admin e personal trainer fazem o mesmo para qualquer usuário. O backend decide o
 * acesso (`nutrition_access.py`) e calcula tudo (motor `domain/nutrition`); a tela só exibe.
 */
export function PlanoClient() {
  const Header = usePresentationSlot('nutritionHeader');
  const currentUserQuery = useQuery({
    queryKey: ['current-user'],
    queryFn: fetchCurrentUser,
    staleTime: 60_000,
    retry: false,
  });
  // nutricao.plano/editar com escopo alunos ou todos (RBAC), não role; só alunos = lista dos vinculados.
  const { canManageOthers: canManage, studentsOnly } = planoNutricionalControls(currentUserQuery.data?.permissions);

  return (
    <Stack gap="xl">
      {Header ? (
        <Header
          active="/nutricao/plano"
          title="Plano nutricional"
          description={
            canManage
              ? 'Defina a estratégia e os parâmetros, confira a semana calculada pelo motor e publique.'
              : 'Escolha sua estratégia, seu alvo e como distribuir as calorias; o motor calcula suas metas.'
          }
        />
      ) : (
      <div>
        <NutritionSubnav active="/nutricao/plano" />
        <Title order={1} c="var(--mf-ink)" mt="xs">
          Plano nutricional
        </Title>
        <Text c="var(--mf-ink-2)" size="md">
          {canManage
            ? 'Defina a estratégia e os parâmetros, confira a semana calculada pelo motor e publique.'
            : 'Escolha sua estratégia, seu alvo e como distribuir as calorias; o motor calcula suas metas.'}
        </Text>
      </div>
      )}
      {currentUserQuery.isLoading && <Text c="var(--mf-ink-2)">Carregando...</Text>}
      {currentUserQuery.isSuccess &&
        (canManage ? (
          <PlanManager initialUser={planoInicial(currentUserQuery.data)} studentsOnly={studentsOnly} />
        ) : (
          <>
            <MyPlanView />
            <PlanManager fixedUserId={currentUserQuery.data.id} />
          </>
        ))}
    </Stack>
  );
}
