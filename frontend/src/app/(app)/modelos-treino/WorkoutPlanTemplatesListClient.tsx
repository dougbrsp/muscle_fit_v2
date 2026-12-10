'use client';

import dynamic from 'next/dynamic';
import { ActionIcon, Alert, Badge, Button, Group, Menu, Modal, Select, Stack, Switch, Table, Text, TextInput, Title } from '@mantine/core';
import { useDisclosure, useMediaQuery } from '@mantine/hooks';
import {
  IconAlertTriangle,
  IconChartBar,
  IconCopy,
  IconDots,
  IconPlus,
  IconSearch,
  IconSparkles,
  IconTrash,
  IconUsers,
} from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { apiFetch, ApiError } from '@/lib/api';
import type { SessionUser } from '@/lib/auth';
import { modeloTreinoItemControls, modelosTreinoControls } from '@/lib/screen-permissions';
import { notifications } from '@mantine/notifications';
import {
  VOLUME_MODE_OPTIONS,
  type ApiListResponse,
  type WorkoutPlanTemplateDetail,
  type WorkoutPlanTemplateListItem,
} from '@/lib/workout-plan-templates-types';
import { BRAND } from '@/theme';
import { TrainingGoalBadge } from '@/components/TrainingGoalBadge';
import { AssignTemplateModal } from './AssignTemplateModal';
import {
  EMPTY_TEMPLATES_FILTERS,
  filterTemplates,
  type TemplateStatusFilter,
  type TemplatesListFilters,
} from './templatesListFilter';
import { versionLabel } from '@/lib/template-versions';

// COD-14: modal sob demanda. Fechado ele não desenha nada, e o componente
// continua sempre montado, então o chunk chega logo depois da hidratação,
// antes de o usuário abrir o modal.
const PeriodizationModal = dynamic(() => import('./PeriodizationModal').then((m) => m.PeriodizationModal), { ssr: false });

async function fetchCurrentUser(): Promise<SessionUser> {
  return apiFetch<SessionUser>('/auth/me');
}

function errorMessage(error: unknown, fallback: string): string {
  if (!(error instanceof ApiError)) return fallback;
  // `detail` objeto ({error, message, ...}): ApiError.message fica no texto padrão de HTTP.
  const d = error.detail as { message?: unknown } | null | undefined;
  return typeof d?.message === 'string' && d.message ? d.message : error.message;
}

function assignedCount(error: unknown): number | null {
  const n = (error instanceof ApiError ? (error.detail as { assigned_count?: unknown } | null | undefined) : null)
    ?.assigned_count;
  return typeof n === 'number' ? n : null;
}

function volumeModeLabel(mode: string): string {
  return VOLUME_MODE_OPTIONS.find((option) => option.value === mode)?.label || mode;
}

/**
 * Listagem de "Modelos de treino" (Fase 4, Etapa 15). Mesmo padrão
 * estrutural de TrainingTypesListClient.tsx (Etapa 14): router inteiro é
 * restrito por permissão no backend (modelos.treino, escopo alunos; 403 para os
 * demais), então a query só dispara depois de `/auth/me` resolver as permissões.
 *
 * Gap documentado (fora de escopo desta etapa): `GET
 * /workout-plan-templates/assigned-to-me` (me_router, aberto a qualquer
 * usuário autenticado) não é exibido aqui — é consumido hoje só pelo popup
 * "Gerar novo plano" de /planos-treino (Etapa 13), fluxo que esta etapa não
 * deve alterar. Um usuário comum não vê "Modelos de treino" na navegação
 * (item de nav restrito a admin/PT) nem tem acesso a este CRUD.
 */
export function WorkoutPlanTemplatesListClient() {
  const router = useRouter();
  const qc = useQueryClient();
  const isMobile = useMediaQuery('(max-width: 48em)');

  // Mesma query key usada pelo AppShellLayout — o React Query dedupa.
  const currentUserQuery = useQuery({
    queryKey: ['current-user'],
    queryFn: fetchCurrentUser,
    staleTime: 60_000,
    retry: false,
  });
  // Permissões efetivas (RBAC), espelho do require_permission de /workout-plan-templates (escopo alunos);
  // o que cada linha permite (dono x público alheio) vem de `modeloTreinoItemControls`.
  const ctrl = modelosTreinoControls(currentUserQuery.data?.permissions);
  const canManage = ctrl.canAccess;

  const templatesQuery = useQuery({
    queryKey: ['workout-plan-templates'],
    queryFn: () => apiFetch<ApiListResponse<WorkoutPlanTemplateListItem>>('/workout-plan-templates'),
    enabled: currentUserQuery.isSuccess && canManage,
    retry: false,
  });

  const forbidden = templatesQuery.error instanceof ApiError && templatesQuery.error.status === 403;

  const toggleStatusMutation = useMutation({
    mutationFn: ({ id, isActive }: { id: number; isActive: boolean }) =>
      apiFetch<WorkoutPlanTemplateDetail>(`/workout-plan-templates/${id}/status`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: isActive }),
      }),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ['workout-plan-templates'] });
    },
  });

  const duplicateMutation = useMutation({
    mutationFn: (id: number) =>
      apiFetch<WorkoutPlanTemplateDetail>(`/workout-plan-templates/${id}/duplicate`, { method: 'POST' }),
    onSuccess: async () => {
      notifications.show({
        color: 'green',
        message: 'Cópia criada como privada e sua. Abra-a para editar ou torná-la pública.',
      });
      await qc.invalidateQueries({ queryKey: ['workout-plan-templates'] });
    },
    onError: (error) => {
      notifications.show({ color: 'red', message: errorMessage(error, 'Não foi possível duplicar o modelo.') });
    },
  });

  const [deleteTarget, setDeleteTarget] = useState<WorkoutPlanTemplateListItem | null>(null);
  const [deleteOpened, { open: openDelete, close: closeDelete }] = useDisclosure(false);

  const deleteMutation = useMutation({
    mutationFn: (id: number) => apiFetch(`/workout-plan-templates/${id}`, { method: 'DELETE' }),
    onSuccess: async () => {
      closeDelete();
      setDeleteTarget(null);
      await qc.invalidateQueries({ queryKey: ['workout-plan-templates'] });
    },
  });

  function confirmDelete(template: WorkoutPlanTemplateListItem) {
    deleteMutation.reset();
    setDeleteTarget(template);
    openDelete();
  }

  // Modal do Motor de Periodização (PR-17). O botão que o abre segue
  // `ctrl.canGenerateDraft` (ia.modelo_periodizacao, escopo todos), o mesmo gate de
  // `POST /workout-plan-templates/periodization-drafts` no backend; o gate aqui é de UI,
  // não de segurança.
  const [periodizationOpened, { open: openPeriodization, close: closePeriodization }] = useDisclosure(false);

  const [filters, setFilters] = useState<TemplatesListFilters>(EMPTY_TEMPLATES_FILTERS);

  const [assignTarget, setAssignTarget] = useState<WorkoutPlanTemplateListItem | null>(null);
  const [assignOpened, { open: openAssign, close: closeAssign }] = useDisclosure(false);

  function openAssignModal(template: WorkoutPlanTemplateListItem) {
    setAssignTarget(template);
    openAssign();
  }

  if (currentUserQuery.isSuccess && !canManage) {
    return (
      <Stack gap="md">
        <Title order={1} c={BRAND.textPrimary}>
          Modelos de treino
        </Title>
        <Alert color="red" icon={<IconAlertTriangle size={16} />} radius="md">
          Acesso restrito a quem tem permissão para gerir modelos de treino.
        </Alert>
      </Stack>
    );
  }

  if (forbidden) {
    return (
      <Stack gap="md">
        <Title order={1} c={BRAND.textPrimary}>
          Modelos de treino
        </Title>
        <Alert color="red" icon={<IconAlertTriangle size={16} />} radius="md">
          {errorMessage(templatesQuery.error, 'Acesso restrito a quem tem permissão para gerir modelos de treino.')}
        </Alert>
      </Stack>
    );
  }

  const allItems = templatesQuery.data?.items || [];
  const desktop = isMobile === false;
  // Filtros só no desktop; no mobile a lista segue completa.
  const items = desktop
    ? filterTemplates(allItems, filters, (t) => {
        return modeloTreinoItemControls(currentUserQuery.data?.permissions, currentUserQuery.data?.id, t).isOwner;
      })
    : allItems;

  return (
    <Stack gap="xl">
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <div>
          <Title order={1} c={BRAND.textPrimary}>
            Modelos de treino
          </Title>
          <Text c={BRAND.textMuted} size="md">
            Monte fichas-modelo reutilizáveis com slots cíclicos de grupo muscular/cardio e atribua a usuários. O
            motor de geração de ficha usa o modelo atribuído ao usuário antes de cair no comportamento padrão
            (ABC/Full Body).
          </Text>
        </div>
        <Group gap="sm" wrap="wrap" align={desktop ? 'flex-start' : undefined}>
          {ctrl.canGenerateDraft && (
            <Stack gap={2} align="flex-start" display={desktop ? undefined : 'contents'}>
              <Button
                variant="light"
                color="brand"
                leftSection={<IconSparkles size={16} />}
                onClick={openPeriodization}
              >
                {desktop ? 'Gerar com IA' : 'Gerar modelo automaticamente'}
              </Button>
              {desktop && (
                <Text size="xs" c={BRAND.textMuted}>
                  A IA monta um rascunho a partir do seu objetivo.
                </Text>
              )}
            </Stack>
          )}
          {ctrl.canEdit && (
            <Stack gap={2} align="flex-start" display={desktop ? undefined : 'contents'}>
              <Button
                color="brand"
                leftSection={<IconPlus size={16} />}
                onClick={() => router.push('/modelos-treino/novo')}
              >
                Novo modelo
              </Button>
              {desktop && (
                <Text size="xs" c={BRAND.textMuted}>
                  Você monta do zero, slot a slot.
                </Text>
              )}
            </Stack>
          )}
        </Group>
      </Group>

      {(currentUserQuery.isLoading || templatesQuery.isLoading) && <Text c={BRAND.textMuted}>Carregando...</Text>}
      {templatesQuery.isError && !forbidden && (
        <Alert color="red" icon={<IconAlertTriangle size={16} />}>
          {errorMessage(templatesQuery.error, 'Não foi possível carregar os modelos de treino.')}
        </Alert>
      )}

      {templatesQuery.isSuccess && desktop && (
        <Group gap="sm" align="flex-end" wrap="wrap">
          <TextInput
            aria-label="Buscar por nome"
            placeholder="Buscar por nome"
            leftSection={<IconSearch size={16} />}
            value={filters.search}
            onChange={(e) => setFilters({ ...filters, search: e.currentTarget.value })}
          />
          <Select
            aria-label="Filtrar por modo"
            w={220}
            allowDeselect={false}
            data={[{ value: 'todos', label: 'Todos os modos' }, ...VOLUME_MODE_OPTIONS]}
            value={filters.mode}
            onChange={(v) => setFilters({ ...filters, mode: v ?? 'todos' })}
          />
          <Select
            aria-label="Filtrar por status"
            w={170}
            allowDeselect={false}
            data={[
              { value: 'todos', label: 'Todos os status' },
              { value: 'ativo', label: 'Ativos' },
              { value: 'inativo', label: 'Inativos' },
              { value: 'rascunho', label: 'Com rascunho' },
            ]}
            value={filters.status}
            onChange={(v) => setFilters({ ...filters, status: (v ?? 'todos') as TemplateStatusFilter })}
          />
          <Switch
            color="brand"
            label="Só os meus"
            checked={filters.onlyMine}
            onChange={(e) => setFilters({ ...filters, onlyMine: e.currentTarget.checked })}
          />
        </Group>
      )}

      {templatesQuery.isSuccess && (
        <Table.ScrollContainer minWidth={760}>
          <Table striped highlightOnHover withTableBorder verticalSpacing="sm">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Nome</Table.Th>
                <Table.Th>Modo</Table.Th>
                <Table.Th>Atribuições</Table.Th>
                <Table.Th>Status</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {items.map((template) => {
                const item = modeloTreinoItemControls(
                  currentUserQuery.data?.permissions,
                  currentUserQuery.data?.id,
                  template,
                );
                return (
                <Table.Tr
                  key={template.id}
                  {...(desktop
                    ? {
                        style: { cursor: 'pointer' },
                        onClick: () => router.push(`/modelos-treino/${template.id}`),
                      }
                    : {})}
                >
                  <Table.Td>
                    <Group gap={6} wrap="nowrap">
                      <Text
                        fw={600}
                        c={BRAND.textPrimary}
                        style={{ cursor: 'pointer' }}
                        onClick={desktop ? undefined : () => router.push(`/modelos-treino/${template.id}`)}
                      >
                        {template.name}
                      </Text>
                      {versionLabel(template.current_version?.number) && (
                        <Badge variant="outline" color="gray" size="sm" title="Versão vigente do modelo">
                          {versionLabel(template.current_version?.number)}
                        </Badge>
                      )}
                      <TrainingGoalBadge value={template.training_goal} onlyNonDefault />
                      <Badge
                        variant="light"
                        color={template.visibility === 'privado' ? 'violet' : 'blue'}
                        size="sm"
                        title={
                          template.visibility === 'privado'
                            ? 'Só o dono e os administradores veem este modelo'
                            : 'Todos os personal trainers veem este modelo'
                        }
                      >
                        {template.visibility === 'privado' ? 'Privado' : 'Público'}
                      </Badge>
                      {template.has_draft && (
                        <Badge variant="light" color="yellow" size="sm" title="Há um rascunho não publicado">
                          Rascunho
                        </Badge>
                      )}
                    </Group>
                    {template.description && (
                      <Text size="xs" c={BRAND.textMuted}>
                        {template.description}
                      </Text>
                    )}
                    {template.created_by_username && (
                      <Text size="xs" c={BRAND.textMuted}>
                        Dono: {item.isOwner ? 'você' : template.created_by_username}
                      </Text>
                    )}
                  </Table.Td>
                  <Table.Td>
                    <Badge variant="light" color={template.volume_mode === 'equipment_series' ? 'teal' : 'gray'}>
                      {volumeModeLabel(template.volume_mode)}
                    </Badge>
                  </Table.Td>
                  <Table.Td>
                    <Badge variant="light" color="brand">
                      {template.assignments_count}
                    </Badge>
                  </Table.Td>
                  <Table.Td onClick={desktop ? (e) => e.stopPropagation() : undefined}>
                    <Switch
                      color="brand"
                      checked={template.is_active}
                      label={template.is_active ? 'Ativo' : 'Inativo'}
                      disabled={!item.canWrite}
                      onChange={(event) =>
                        toggleStatusMutation.mutate({ id: template.id, isActive: event.currentTarget.checked })
                      }
                    />
                  </Table.Td>
                  <Table.Td onClick={desktop ? (e) => e.stopPropagation() : undefined}>
                    {desktop ? (
                      <Group gap={4} justify="flex-end" wrap="nowrap">
                        <Button
                          size="xs"
                          variant="light"
                          color="brand"
                          onClick={() => router.push(`/modelos-treino/${template.id}`)}
                        >
                          {item.canWrite ? 'Editar' : 'Ver'}
                        </Button>
                        {(ctrl.canView || item.canAssign || item.canDuplicate || item.canDelete) && (
                        <Menu position="bottom-end" withinPortal>
                          <Menu.Target>
                            <ActionIcon variant="subtle" color="gray" aria-label={`Mais ações de ${template.name}`}>
                              <IconDots size={18} />
                            </ActionIcon>
                          </Menu.Target>
                          <Menu.Dropdown>
                            {ctrl.canView && (
                              <Menu.Item
                                leftSection={<IconChartBar size={14} />}
                                onClick={() => router.push(`/diagnostico-volume/${template.id}`)}
                              >
                                Diagnóstico de volume
                              </Menu.Item>
                            )}
                            {item.canAssign && (
                              <Menu.Item leftSection={<IconUsers size={14} />} onClick={() => openAssignModal(template)}>
                                Atribuir
                              </Menu.Item>
                            )}
                            {item.canDuplicate && (
                              <Menu.Item
                                leftSection={<IconCopy size={14} />}
                                disabled={duplicateMutation.isPending && duplicateMutation.variables === template.id}
                                onClick={() => duplicateMutation.mutate(template.id)}
                              >
                                Duplicar
                              </Menu.Item>
                            )}
                            {item.canDelete && (
                              <Menu.Item
                                color="red"
                                leftSection={<IconTrash size={14} />}
                                onClick={() => confirmDelete(template)}
                              >
                                Excluir
                              </Menu.Item>
                            )}
                          </Menu.Dropdown>
                        </Menu>
                        )}
                      </Group>
                    ) : (
                    <Group gap={4} justify="flex-end" wrap="nowrap">
                          <Button
                            size="xs"
                            variant="light"
                            color="brand"
                            onClick={() => router.push(`/modelos-treino/${template.id}`)}
                          >
                            {item.canWrite ? 'Editar' : 'Ver'}
                          </Button>
                          {ctrl.canView && (
                            <Button
                              size="xs"
                              variant="light"
                              color="brand"
                              leftSection={<IconChartBar size={14} />}
                              onClick={() => router.push(`/diagnostico-volume/${template.id}`)}
                            >
                              Diagnóstico de volume
                            </Button>
                          )}
                          {item.canAssign && (
                            <Button
                              size="xs"
                              variant="light"
                              color="brand"
                              leftSection={<IconUsers size={14} />}
                              onClick={() => openAssignModal(template)}
                            >
                              Atribuir
                            </Button>
                          )}
                          {item.canDuplicate && (
                            <Button
                              size="xs"
                              variant="light"
                              color="brand"
                              leftSection={<IconCopy size={14} />}
                              loading={duplicateMutation.isPending && duplicateMutation.variables === template.id}
                              onClick={() => duplicateMutation.mutate(template.id)}
                            >
                              Duplicar
                            </Button>
                          )}
                          {item.canDelete && (
                            <Button
                              size="xs"
                              variant="light"
                              color="red"
                              leftSection={<IconTrash size={14} />}
                              onClick={() => confirmDelete(template)}
                            >
                              Excluir
                            </Button>
                          )}
                        </Group>
                    )}
                  </Table.Td>
                </Table.Tr>
                );
              })}
              {items.length === 0 && (
                <Table.Tr>
                  <Table.Td colSpan={6}>
                    <Text c={BRAND.textMuted} ta="center" py="md">
                      {allItems.length > 0 ? 'Nenhum modelo corresponde aos filtros.' : 'Nenhum modelo de treino cadastrado ainda.'}
                    </Text>
                  </Table.Td>
                </Table.Tr>
              )}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}

      <Modal
        opened={deleteOpened}
        onClose={closeDelete}
        title="Confirmar exclusão"
        size="sm"
        fullScreen={isMobile}
        radius={isMobile ? 0 : undefined}
      >
        <Stack gap="md">
          <Text c={BRAND.textPrimary}>
            Excluir o modelo &quot;{deleteTarget?.name}&quot;? Essa ação não pode ser desfeita e remove também suas
            atribuições ({deleteTarget?.assignments_count ?? 0}).
          </Text>
          {deleteMutation.isError && (
            <Alert color="red" icon={<IconAlertTriangle size={16} />}>
              {errorMessage(deleteMutation.error, 'Não foi possível excluir o modelo de treino.')}
              {assignedCount(deleteMutation.error) != null && ` Alunos atribuídos: ${assignedCount(deleteMutation.error)}.`}
            </Alert>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={closeDelete}>
              Cancelar
            </Button>
            <Button
              color="red"
              leftSection={<IconTrash size={16} />}
              loading={deleteMutation.isPending}
              onClick={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
            >
              Excluir
            </Button>
          </Group>
        </Stack>
      </Modal>

      <PeriodizationModal opened={periodizationOpened} onClose={closePeriodization} />

      {assignTarget && (
        <AssignTemplateModal
          templateId={assignTarget.id}
          opened={assignOpened}
          onClose={() => {
            closeAssign();
            setAssignTarget(null);
          }}
          onAssigned={() => qc.invalidateQueries({ queryKey: ['workout-plan-templates'] })}
        />
      )}
    </Stack>
  );
}
