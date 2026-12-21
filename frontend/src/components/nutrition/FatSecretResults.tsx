'use client';

import { Alert, Badge, Group, Loader, Paper, Stack, Text, Title, UnstyledButton } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ApiError } from '@/lib/api';
import { usePermissions } from '@/lib/use-permissions';
import { externalFoodKeys, importFatSecretFood, searchFatSecretFoods } from '@/lib/nutrition-api';
import type { ExternalFoodResponse } from '@/lib/nutrition-types';
import { FatSecretAttribution } from './FatSecretAttribution';

// Constantes de UX (não regra de negócio): a cota da FatSecret é limitada, então busca menos que a local.
const ATRASO_DA_BUSCA_MS = 600;
const TERMO_MINIMO = 3;

function mensagemDaImportacao(error: unknown): string {
  if (error instanceof ApiError && (error.status === 429 || error.status === 422)) {
    const d = error.detail as { message?: unknown } | undefined;
    return typeof d?.message === 'string' && d.message ? d.message : 'Não foi possível importar o alimento da FatSecret.';
  }
  if (error instanceof ApiError && error.status === 403) return 'Você não tem permissão para importar alimentos.';
  if (error instanceof ApiError && error.status === 503) return 'A FatSecret está indisponível agora. Tente de novo mais tarde.';
  return 'Não foi possível importar o alimento da FatSecret.';
}

type Props = {
  /** Termo digitado na busca local (já sem espaços nas pontas). */
  term: string;
  /** O alimento importado vira item normal do catálogo e segue o mesmo caminho da seleção local. */
  onImported: (food: ExternalFoodResponse) => void;
};

/** Seção "FatSecret" abaixo dos resultados locais: some se indisponível, vazia ou com erro. */
export function FatSecretResults({ term, onImported }: Props) {
  const podeImportar = usePermissions().can('nutricao.alimentos', 'editar');
  const [busca] = useDebouncedValue(term, ATRASO_DA_BUSCA_MS);
  const query = useQuery({
    queryKey: externalFoodKeys.fatsecretSearch(busca),
    queryFn: () => searchFatSecretFoods(busca),
    enabled: podeImportar && busca.length >= TERMO_MINIMO,
    retry: false,
    staleTime: 5 * 60_000,
  });
  const importacao = useMutation({ mutationFn: (foodId: string) => importFatSecretFood(foodId), onSuccess: onImported });

  const data = query.data;
  if (!podeImportar || busca.length < TERMO_MINIMO || query.isError || !data || data.unavailable || data.items.length === 0) return null;

  return (
    <Paper withBorder radius="md" p="sm" bg="var(--mf-card)" data-testid="fatsecret-results">
      <Stack gap="xs">
        <Group justify="space-between">
          <Title order={5} c="var(--mf-ink)">
            FatSecret
          </Title>
          {data.attribution && <FatSecretAttribution text={data.attribution.text} url={data.attribution.url} />}
        </Group>
        {importacao.isError && (
          <Alert color="red" role="alert">
            {mensagemDaImportacao(importacao.error)}
          </Alert>
        )}
        {data.items.map((item) => (
          <UnstyledButton
            key={item.food_id}
            onClick={() => importacao.mutate(item.food_id)}
            disabled={importacao.isPending}
            aria-label={`Importar ${item.name}`}
            style={{ minHeight: 44 }}
          >
            <Group gap="xs" justify="space-between" wrap="nowrap">
              <div>
                <Text size="sm" fw={600} c="var(--mf-ink)" lang="en">
                  {item.name}
                </Text>
                <Text size="xs" c="var(--mf-ink-2)">
                  {[item.brand, item.description].filter(Boolean).join(' · ')}
                </Text>
              </div>
              {importacao.isPending && importacao.variables === item.food_id ? (
                <Loader size="xs" />
              ) : (
                <Badge size="sm" variant="light" color="gray">
                  FatSecret
                </Badge>
              )}
            </Group>
          </UnstyledButton>
        ))}
      </Stack>
    </Paper>
  );
}
