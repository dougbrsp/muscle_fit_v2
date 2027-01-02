'use client';

import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Divider,
  Group,
  Loader,
  Modal,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { IconAlertTriangle, IconTrash } from '@tabler/icons-react';
import { useMutation, useQueries, useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { apiFetch, ApiError } from '@/lib/api';
import { equipmentOptionLabel } from '@/lib/equipment-label';
import {
  MUSCLE_CONTRIBUTION_ROLE_OPTIONS,
  MUSCLE_CONTRIBUTION_WEIGHT_INPUT,
  type ApiListResponse,
  type ExerciseDetailResponse,
  type ExerciseDuplicateResponse,
  type ExerciseMuscleContribution,
  type MuscleGroupOption,
} from '@/lib/exercise-catalog-admin-types';
import type { Equipment } from '@/lib/gyms-types';
import { defaultWeightsForRole } from '@/lib/muscle-contribution-weights';
import { segurancaTreinoControls } from '@/lib/screen-permissions';
import {
  equipmentExerciseSafetyPath,
  equipmentExerciseSafetyQueryKey,
  type EquipmentExerciseSafety,
} from '@/lib/training-safety';
import { fetchCurrentUser } from '@/lib/use-is-admin';
import {
  buildDuplicatePayload,
  initialDuplicateState,
  validateDuplicateName,
  type DuplicateContributionRow,
  type DuplicateState,
} from './duplicateExerciseModel';
import { MOVEMENT_OPTIONS, NO_MOVEMENT_LABEL } from '@/lib/movement-patterns';
import { DEFAULT_MEASURE_SELECT_DATA } from './ExerciseDetailDrawer';

type Role = ExerciseMuscleContribution['role'];

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

/**
 * Duplicar exercício (#467): carrega o original (mesmas queries do drawer),
 * mostra a cópia editável e cria tudo num único
 * `POST /exercises/{id}/duplicate`. A segurança do par só é lida e enviada
 * com `admin.seguranca_treino`/`editar`.
 */
export function DuplicateExerciseModal({
  opened,
  exerciseId,
  onClose,
  onCreated,
}: {
  opened: boolean;
  exerciseId: number | null;
  onClose: () => void;
  onCreated: (newExerciseId: number) => void;
}) {
  const enabled = opened && exerciseId != null;

  const currentUserQuery = useQuery({ queryKey: ['current-user'], queryFn: fetchCurrentUser, staleTime: 60_000, retry: false });
  const canSafety = segurancaTreinoControls(currentUserQuery.data?.permissions).canEdit;

  const detailQuery = useQuery({
    queryKey: ['exercise-catalog-admin-exercise-detail', exerciseId] as const,
    queryFn: () => apiFetch<ExerciseDetailResponse>(`/exercises/${exerciseId}`),
    enabled,
  });
  const detail = detailQuery.data;
  const links = detail?.equipment_links ?? [];

  const safetyQueries = useQueries({
    queries: links.map((link) => ({
      queryKey: equipmentExerciseSafetyQueryKey(link.id),
      queryFn: () => apiFetch<EquipmentExerciseSafety>(equipmentExerciseSafetyPath(link.id)),
      enabled: enabled && canSafety,
    })),
  });
  const safetyError = canSafety ? safetyQueries.find((q) => q.isError)?.error : undefined;
  const safetyReady = !canSafety || safetyQueries.every((q) => q.isSuccess);
  const ready = Boolean(detail) && !currentUserQuery.isLoading && safetyReady;

  const muscleGroupsQuery = useQuery({
    queryKey: ['exercise-catalog-admin-muscle-groups'],
    queryFn: () => apiFetch<ApiListResponse<MuscleGroupOption>>('/muscle-groups'),
    enabled,
    staleTime: 60_000,
  });
  const equipmentQuery = useQuery({
    queryKey: ['exercise-catalog-admin-equipment-catalog'],
    queryFn: () => apiFetch<ApiListResponse<Equipment>>('/equipment?active_only=true'),
    enabled,
    staleTime: 60_000,
  });

  const [form, setForm] = useState<DuplicateState | null>(null);
  const [nameTouched, setNameTouched] = useState(false);
  const [newGroupId, setNewGroupId] = useState<string | null>(null);
  const [newRole, setNewRole] = useState<Role>('PRIMARY');
  const [newEquipmentId, setNewEquipmentId] = useState<string | null>(null);

  const duplicateMutation = useMutation({
    mutationFn: (state: DuplicateState) =>
      apiFetch<ExerciseDuplicateResponse>(`/exercises/${exerciseId}/duplicate`, {
        method: 'POST',
        body: JSON.stringify(buildDuplicatePayload(state)),
      }),
    onSuccess: (data) => onCreated(data.item.id),
  });

  // Uma vez por abertura: refetch das queries não pode apagar a edição em curso.
  useEffect(() => {
    if (!opened) {
      setForm(null);
      setNameTouched(false);
      setNewGroupId(null);
      setNewRole('PRIMARY');
      setNewEquipmentId(null);
      duplicateMutation.reset();
      return;
    }
    if (form || !ready || !detail) return;
    const safetyByLink: Record<number, EquipmentExerciseSafety | undefined> = {};
    detail.equipment_links.forEach((link, index) => {
      safetyByLink[link.id] = safetyQueries[index]?.data;
    });
    setForm(initialDuplicateState(detail.exercise, detail.muscle_contributions, detail.equipment_links, safetyByLink, canSafety));
    // `safetyQueries` muda de identidade a cada render; `ready` já cobre o carregamento.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened, ready, detail, canSafety, form]);

  function set<K extends keyof DuplicateState>(field: K, value: DuplicateState[K]) {
    setForm((prev) => (prev ? { ...prev, [field]: value } : prev));
  }

  function updateContribution(groupId: number, patch: Partial<DuplicateContributionRow>) {
    setForm((prev) =>
      prev ? { ...prev, contributions: prev.contributions.map((c) => (c.muscle_group_id === groupId ? { ...c, ...patch } : c)) } : prev,
    );
  }

  function addContribution() {
    const group = muscleGroupsQuery.data?.items.find((g) => String(g.id) === newGroupId);
    if (!form || !group) return;
    const weights = defaultWeightsForRole(newRole);
    set('contributions', [
      ...form.contributions,
      { muscle_group_id: group.id, muscle_group_name: group.name, role: newRole, stimulus_weight: weights.stimulus, fatigue_weight: weights.fatigue },
    ]);
    setNewGroupId(null);
    setNewRole('PRIMARY');
  }

  function addLink() {
    const equipment = equipmentQuery.data?.items.find((e) => String(e.id) === newEquipmentId);
    if (!form || !equipment) return;
    set('links', [...form.links, { equipment_id: equipment.id, equipment_name: equipment.name, notes: null }]);
    setNewEquipmentId(null);
  }

  const nameError = form ? validateDuplicateName(form) : null;
  const conflictError =
    duplicateMutation.error instanceof ApiError && duplicateMutation.error.status === 409 ? duplicateMutation.error.message : null;
  const otherError = duplicateMutation.isError && !conflictError ? duplicateMutation.error : null;

  const assignedGroups = new Set(form?.contributions.map((c) => c.muscle_group_id));
  const availableGroups = (muscleGroupsQuery.data?.items ?? []).filter((g) => !assignedGroups.has(g.id));
  const linkedEquipment = new Set(form?.links.map((l) => l.equipment_id));
  const availableEquipment = (equipmentQuery.data?.items ?? []).filter((e) => !linkedEquipment.has(e.id));

  // Sem saber as permissões não dá para decidir se a segurança do par vai junto.
  const loadError = detailQuery.isError ? detailQuery.error : currentUserQuery.isError ? currentUserQuery.error : safetyError;

  function submit() {
    setNameTouched(true);
    if (!form || nameError || loadError) return;
    duplicateMutation.mutate(form);
  }

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={detail ? `Duplicar "${detail.exercise.name}"` : 'Duplicar exercício'}
      size="xl"
      centered
    >
      {loadError ? (
        <Alert color="red" icon={<IconAlertTriangle size={16} />}>
          {detailQuery.isError
            ? errorMessage(loadError, 'Não foi possível carregar o exercício.')
            : currentUserQuery.isError
              ? `${errorMessage(loadError, 'Não foi possível carregar suas permissões.')} A cópia não pode ser criada sem elas.`
              : `${errorMessage(loadError, 'Não foi possível carregar a segurança dos equipamentos.')} A cópia não pode ser criada sem ela.`}
        </Alert>
      ) : !form ? (
        <Group>
          <Loader size="sm" color="mf" />
          <Text c="var(--mf-ink-2)">Carregando exercício...</Text>
        </Group>
      ) : (
        <Stack gap="sm">
          <Text size="sm" c="var(--mf-ink-2)">
            A cópia nasce ativa, com os campos, contribuições musculares e equipamentos abaixo. Apelidos, mapeamentos
            externos, descrição de execução e equipamento preferido não são copiados. A cópia usa os dados salvos do
            exercício.
          </Text>
          {!canSafety && form.links.length > 0 && (
            <Text size="sm" c="var(--mf-ink-2)">
              Sem permissão de segurança de treino: os equipamentos vão sem a segurança do par.
            </Text>
          )}
          <TextInput
            label="Nome"
            value={form.name}
            onChange={(event) => {
              if (conflictError) duplicateMutation.reset();
              set('name', event.currentTarget.value);
            }}
            onBlur={() => setNameTouched(true)}
            error={conflictError ?? (nameTouched ? nameError : null)}
            required
            data-autofocus
          />
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <TextInput label="Posição corporal" value={form.body_position} onChange={(e) => set('body_position', e.currentTarget.value)} />
            <Select
              label="Movimento"
              placeholder={NO_MOVEMENT_LABEL}
              clearable
              searchable
              data={MOVEMENT_OPTIONS}
              value={form.movement || null}
              onChange={(v) => set('movement', v ?? '')}
            />
            <TextInput label="Trajetória" value={form.trajectory} onChange={(e) => set('trajectory', e.currentTarget.value)} />
            <TextInput
              label="Padrão biomecânico"
              value={form.biomechanical_pattern}
              onChange={(e) => set('biomechanical_pattern', e.currentTarget.value)}
            />
            <TextInput label="Articulação principal" value={form.primary_joint} onChange={(e) => set('primary_joint', e.currentTarget.value)} />
            <TextInput
              label="Vetor de resistência"
              value={form.resistance_vector}
              onChange={(e) => set('resistance_vector', e.currentTarget.value)}
            />
          </SimpleGrid>
          <TextInput label="Palavras-chave" value={form.keywords} onChange={(e) => set('keywords', e.currentTarget.value)} />
          <Textarea label="Descrição" autosize minRows={2} value={form.description} onChange={(e) => set('description', e.currentTarget.value)} />
          <Group>
            <Switch label="Unilateral" checked={form.is_unilateral} onChange={(e) => set('is_unilateral', e.currentTarget.checked)} />
            <Switch label="Composto" checked={form.is_compound ?? false} onChange={(e) => set('is_compound', e.currentTarget.checked)} />
          </Group>
          <Select
            label="Medida padrão"
            placeholder="Sem padrão"
            clearable
            data={DEFAULT_MEASURE_SELECT_DATA}
            value={form.default_measure || null}
            onChange={(v) => set('default_measure', v ?? '')}
          />
          <Switch
            label="Laboral (sem progressão)"
            checked={form.is_laboral}
            onChange={(e) => set('is_laboral', e.currentTarget.checked)}
          />
          {form.is_laboral && (
            <SimpleGrid cols={{ base: 1, sm: 3 }}>
              <NumberInput
                label="Séries padrão"
                placeholder="Da ficha"
                allowDecimal={false}
                inputMode="numeric"
                allowNegative={false}
                value={form.laboral_default_sets}
                onChange={(v) => set('laboral_default_sets', v === '' ? '' : Number(v))}
              />
              <NumberInput
                label="Reps padrão"
                placeholder="Da ficha"
                allowDecimal={false}
                inputMode="numeric"
                allowNegative={false}
                value={form.laboral_default_reps}
                onChange={(v) => set('laboral_default_reps', v === '' ? '' : Number(v))}
              />
              <NumberInput
                label="Carga padrão (kg)"
                placeholder="Sem carga"
                decimalSeparator=","
                allowNegative={false}
                value={form.laboral_default_load_kg}
                onChange={(v) => set('laboral_default_load_kg', v === '' ? '' : Number(v))}
              />
            </SimpleGrid>
          )}

          <Divider label="Contribuições musculares" />
          <Stack gap={6}>
            {form.contributions.map((c) => (
              <Group key={c.muscle_group_id} gap="xs" align="flex-end" wrap="wrap">
                <Text size="sm" c="var(--mf-ink)" w={160}>
                  {c.muscle_group_name}
                </Text>
                <Select
                  size="xs"
                  aria-label={`Papel de ${c.muscle_group_name}`}
                  data={MUSCLE_CONTRIBUTION_ROLE_OPTIONS}
                  value={c.role}
                  onChange={(value) => value && updateContribution(c.muscle_group_id, { role: value as Role })}
                  allowDeselect={false}
                  w={140}
                />
                <NumberInput
                  size="xs"
                  aria-label={`Estímulo de ${c.muscle_group_name}`}
                  {...MUSCLE_CONTRIBUTION_WEIGHT_INPUT}
                  value={c.stimulus_weight}
                  onChange={(v) => updateContribution(c.muscle_group_id, { stimulus_weight: typeof v === 'number' ? v : 0 })}
                  w={90}
                />
                <NumberInput
                  size="xs"
                  aria-label={`Fadiga de ${c.muscle_group_name}`}
                  {...MUSCLE_CONTRIBUTION_WEIGHT_INPUT}
                  value={c.fatigue_weight}
                  onChange={(v) => updateContribution(c.muscle_group_id, { fatigue_weight: typeof v === 'number' ? v : 0 })}
                  w={90}
                />
                <ActionIcon
                  color="red"
                  variant="subtle"
                  aria-label={`Remover contribuição de ${c.muscle_group_name}`}
                  onClick={() => set('contributions', form.contributions.filter((x) => x.muscle_group_id !== c.muscle_group_id))}
                >
                  <IconTrash size={16} />
                </ActionIcon>
              </Group>
            ))}
            {form.contributions.length === 0 && (
              <Text size="sm" c="var(--mf-ink-2)">
                Nenhuma contribuição muscular.
              </Text>
            )}
          </Stack>
          <Group align="flex-end" wrap="wrap" gap="xs">
            <Select
              label="Grupo muscular"
              placeholder="Selecionar"
              data={availableGroups.map((g) => ({ value: String(g.id), label: g.name }))}
              value={newGroupId}
              onChange={setNewGroupId}
              searchable
              nothingFoundMessage="Nenhum grupo disponível"
              w={200}
            />
            <Select
              label="Papel"
              data={MUSCLE_CONTRIBUTION_ROLE_OPTIONS}
              value={newRole}
              onChange={(value) => setNewRole((value as Role) || 'PRIMARY')}
              allowDeselect={false}
              w={150}
            />
            <Button variant="light" color="mf" onClick={addContribution} disabled={!newGroupId}>
              Adicionar contribuição
            </Button>
          </Group>
          {muscleGroupsQuery.isError && (
            <Alert color="red" icon={<IconAlertTriangle size={16} />}>
              {errorMessage(muscleGroupsQuery.error, 'Não foi possível carregar os grupos musculares.')}
            </Alert>
          )}

          <Divider label="Equipamentos vinculados" />
          <Stack gap={6}>
            {form.links.map((link) => (
              <Stack key={link.equipment_id} gap={2}>
                <Group gap="xs" justify="space-between" wrap="wrap">
                  <Text size="sm" c="var(--mf-ink)">
                    {link.equipment_name}
                  </Text>
                  <ActionIcon
                    color="red"
                    variant="subtle"
                    aria-label={`Remover equipamento ${link.equipment_name}`}
                    onClick={() => set('links', form.links.filter((x) => x.equipment_id !== link.equipment_id))}
                  >
                    <IconTrash size={16} />
                  </ActionIcon>
                </Group>
                {link.safety && (
                  <Group gap={4} wrap="wrap">
                    <Badge size="xs" color="blue" variant="light">
                      Segurança copiada
                    </Badge>
                    {link.safety.max_safe_rpe_override != null && (
                      <Badge size="xs" variant="light">
                        RPE máx. {link.safety.max_safe_rpe_override}
                      </Badge>
                    )}
                    {Object.entries(link.safety.techniques).map(([code, compatible]) => (
                      <Badge key={code} size="xs" color={compatible ? 'grape' : 'red'} variant="light">
                        {code}: {compatible ? 'compatível' : 'incompatível'}
                      </Badge>
                    ))}
                    {link.safety.safety_notes && (
                      <Text size="xs" c="var(--mf-ink-2)">
                        {link.safety.safety_notes}
                      </Text>
                    )}
                  </Group>
                )}
              </Stack>
            ))}
            {form.links.length === 0 && (
              <Text size="sm" c="var(--mf-ink-2)">
                Nenhum equipamento vinculado.
              </Text>
            )}
          </Stack>
          <Group align="flex-end" wrap="wrap" gap="xs">
            <Select
              label="Equipamento"
              placeholder="Selecionar"
              data={availableEquipment.map((e) => ({ value: String(e.id), label: equipmentOptionLabel(e.name, e.manufacturer) }))}
              value={newEquipmentId}
              onChange={setNewEquipmentId}
              searchable
              nothingFoundMessage="Nenhum equipamento disponível"
              w={240}
            />
            <Button variant="light" color="mf" onClick={addLink} disabled={!newEquipmentId}>
              Associar equipamento
            </Button>
          </Group>
          {equipmentQuery.isError && (
            <Alert color="red" icon={<IconAlertTriangle size={16} />}>
              {errorMessage(equipmentQuery.error, 'Não foi possível carregar o catálogo de equipamentos.')}
            </Alert>
          )}

          {otherError && (
            <Alert color="red" icon={<IconAlertTriangle size={16} />}>
              {errorMessage(otherError, 'Não foi possível duplicar o exercício.')}
            </Alert>
          )}
        </Stack>
      )}
      <Group justify="flex-end" mt="md">
        <Button variant="default" onClick={onClose}>
          Cancelar
        </Button>
        <Button color="mf" onClick={submit} loading={duplicateMutation.isPending} disabled={!form || Boolean(nameError) || Boolean(loadError)}>
          Duplicar
        </Button>
      </Group>
    </Modal>
  );
}
