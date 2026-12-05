'use client';

import { Alert, Button, Group, Loader, SimpleGrid, Stack, Text } from '@mantine/core';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { fetchFood, foodKeys, nutritionErrorInfo, updateFood } from '@/lib/nutrition-api';
import { FOOD_PER_100_FIELDS } from '@/lib/nutrition-constants';
import { formatWithUnit } from '@/lib/nutrition-format';
import type { FoodItemPayload, FoodSaveResponse } from '@/lib/nutrition-types';
import { BRAND } from '@/theme';

type Props = {
  existingId: number;
  /** Corpo que o usuário tentou gravar (mesmo do PUT); vira o "novo" e é o que Substituir grava. */
  payload: FoodItemPayload;
  /** Sem a prop, "Manter o existente" não aparece (não haveria o que fazer). */
  onKeep?: (foodId: number) => void;
  onReplaced: (food: FoodSaveResponse) => void;
  onCancel: () => void;
};

type Coluna = { titulo: string; nome: string; marca: string | null; base: string; valores: Record<string, number | string | null> };

function ColunaAlimento({ coluna, campos }: { coluna: Coluna; campos: typeof FOOD_PER_100_FIELDS }) {
  return (
    <Stack gap={2} data-testid={`conflito-${coluna.titulo}`}>
      <Text fw={600} c={BRAND.textPrimary}>
        {coluna.titulo}
      </Text>
      <Text size="sm">
        {coluna.nome}
        {coluna.marca ? ` · ${coluna.marca}` : ''}
      </Text>
      <Text size="xs" c={BRAND.textMuted}>
        Tabela por {coluna.base}
      </Text>
      {campos.map((campo) => (
        <Text key={campo.code} size="xs">
          {campo.label}: {formatWithUnit(coluna.valores[campo.code] as number | null, campo.unit)}
        </Text>
      ))}
    </Stack>
  );
}

/**
 * EAN já cadastrado (409 do cadastro manual ou da confirmação do OFF, #445): mostra o alimento existente e o novo
 * lado a lado. Manter usa o existente; Substituir (só com `can_edit`, depois de confirmar) grava os valores novos NO
 * existente por PUT, sem criar duplicata. Cancelar não altera nada. Permissão e validação são da API.
 */
export function BarcodeConflictReview({ existingId, payload, onKeep, onReplaced, onCancel }: Props) {
  const [confirmando, setConfirmando] = useState(false);
  const existente = useQuery({ queryKey: foodKeys.detail(existingId), queryFn: () => fetchFood(existingId) });
  const substituir = useMutation({ mutationFn: () => updateFood(existingId, payload), onSuccess: onReplaced });
  const food = existente.data;
  const podeEditar = food?.permissions.can_edit === true;
  const erro = substituir.isError ? nutritionErrorInfo(substituir.error, 'Não foi possível substituir o alimento.') : null;

  const atual: Coluna | null = food
    ? {
        titulo: 'Existente',
        nome: food.name,
        marca: food.brand,
        base: `${food.table_base_amount ?? ''} ${food.basis}`.trim(),
        valores: food.per_table_base ?? food.per_100,
      }
    : null;
  const novo: Coluna = {
    titulo: 'Novo',
    nome: String(payload.name ?? ''),
    marca: (payload.brand as string | null) ?? null,
    base: `${payload.table_base_amount ?? ''} ${payload.basis ?? ''}`.trim(),
    valores: payload as Record<string, number | string | null>,
  };

  return (
    <Alert color="yellow" title="Este código de barras já está cadastrado" data-testid="conflito-codigo">
      <Stack gap="sm">
        {existente.isPending && <Loader size="sm" />}
        {existente.isError && (
          <Text size="sm" c="red">
            Não foi possível carregar o alimento existente. Você ainda pode mantê-lo.
          </Text>
        )}
        {atual && (
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md">
            <ColunaAlimento coluna={atual} campos={FOOD_PER_100_FIELDS} />
            <ColunaAlimento coluna={novo} campos={FOOD_PER_100_FIELDS} />
          </SimpleGrid>
        )}
        {food && !podeEditar && (
          <Text size="sm" data-testid="conflito-sem-permissao">
            Você não tem permissão para alterar o alimento existente. Só é possível mantê-lo.
          </Text>
        )}
        {confirmando && podeEditar && (
          <Text size="sm" fw={600} data-testid="conflito-confirmar-texto">
            Substituir os valores de &quot;{food?.name}&quot; pelos novos? O alimento é o mesmo; refeições já registradas não mudam.
          </Text>
        )}
        {erro && (
          <Text size="sm" c="red">
            {erro.message}
          </Text>
        )}
        <Group gap="sm">
          {onKeep && (
            <Button variant="light" color="brand" onClick={() => onKeep(existingId)} style={{ minHeight: 44 }} disabled={substituir.isPending}>
              Manter o existente
            </Button>
          )}
          {podeEditar && !confirmando && (
            <Button variant="light" color="orange" onClick={() => setConfirmando(true)} style={{ minHeight: 44 }}>
              Substituir
            </Button>
          )}
          {podeEditar && confirmando && (
            <Button color="orange" onClick={() => substituir.mutate()} loading={substituir.isPending} style={{ minHeight: 44 }}>
              Confirmar substituição
            </Button>
          )}
          <Button variant="default" onClick={onCancel} disabled={substituir.isPending} style={{ minHeight: 44 }}>
            Cancelar
          </Button>
        </Group>
      </Stack>
    </Alert>
  );
}
