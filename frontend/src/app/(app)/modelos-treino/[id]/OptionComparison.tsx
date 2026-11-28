'use client';

import { Button, Collapse, List, Stack, Text } from '@mantine/core';
import { useEffect, useRef, useState } from 'react';
import {
  previewRedundancy,
  type RedundancyOption,
  type RedundancyPreviewResponse,
} from '@/lib/exercise-redundancy-api';
import { MUSCLE_ROLE_LABELS } from '@/lib/exercise-briefing';
import type { SlotItemAlternative } from '@/lib/workout-plan-templates-types';
import { BRAND } from '@/theme';

/** Perfil de resistência em linhas; nunca infere valor: não cadastrado/`known: false` = desconhecido. */
export function resistanceLines(r: RedundancyOption['resistance']): string[] {
  if (!r.registered) return ['Sem perfil cadastrado'];
  return r.components.map((c) => `${c.label}: ${c.known ? c.value_label : 'desconhecido'}`);
}

/** Papel traduzido só se o projeto já tem rótulo; senão o código como veio. */
export function roleText(role: string): string {
  return MUSCLE_ROLE_LABELS[role.toUpperCase()] ?? role;
}

export function contributionText(
  c: RedundancyOption['contributions'][number],
  nameById: Map<number, string>,
): string {
  return `${nameById.get(c.muscle_group_id) ?? `Grupo #${c.muscle_group_id}`} (${roleText(c.role)})`;
}

const keyOf = (options: SlotItemAlternative[]) => options.map((o) => `${o.equipment_id}:${o.mapping_id}`).join('|');

/** Comparação das opções de uma posição (só com mais de uma). Falha da prévia: mensagem discreta. */
export function OptionComparison({
  options,
  names,
  muscleGroupNameById,
  debounceMs = 600,
}: {
  options: SlotItemAlternative[];
  names: string[];
  muscleGroupNameById: Map<number, string>;
  debounceMs?: number;
}) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<RedundancyPreviewResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const key = keyOf(options);
  const latest = useRef(options);
  latest.current = options;

  useEffect(() => {
    if (!open || latest.current.length < 2) return;
    setFailed(false);
    const ctrl = new AbortController();
    const timer = setTimeout(() => {
      // Sem alvo = todos os pares. shortcut: `targetIndex` da lib é `number`; undefined some no JSON.stringify.
      // Tornar o parâmetro opcional em exercise-redundancy-api.ts quando a lib for liberada.
      previewRedundancy(latest.current, undefined as unknown as number, ctrl.signal, 'unknown')
        .then((res) => {
          if (!ctrl.signal.aborted) setData(res);
        })
        .catch((e) => {
          if (!ctrl.signal.aborted && !(e instanceof DOMException && e.name === 'AbortError')) setFailed(true);
        });
    }, debounceMs);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [open, key, debounceMs]);

  if (options.length < 2) return null;
  return (
    <Stack gap={4} data-testid="option-comparison">
      <Button
        size="compact-xs"
        variant="subtle"
        color="gray"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        style={{ alignSelf: 'flex-start' }}
      >
        {open ? 'Ocultar comparação das opções' : 'Comparar opções'}
      </Button>
      <Collapse in={open}>
        <Stack gap="xs">
          {failed && (
            <Text size="xs" c={BRAND.textMuted}>
              Comparação indisponível no momento.
            </Text>
          )}
          {!failed && !data && (
            <Text size="xs" c={BRAND.textMuted}>
              Carregando comparação…
            </Text>
          )}
          {data?.options?.map((o) => (
            <div key={o.index}>
              <Text size="xs" fw={600} c={BRAND.textPrimary}>
                Opção {o.index + 1}: {names[o.index] ?? ''}
              </Text>
              <List size="xs" spacing={0}>
                {resistanceLines(o.resistance).map((l) => (
                  <List.Item key={l}>{l}</List.Item>
                ))}
              </List>
              {o.contributions.length > 0 && (
                <Text size="xs" c={BRAND.textMuted}>
                  {o.contributions.map((c) => contributionText(c, muscleGroupNameById)).join(' · ')}
                </Text>
              )}
            </div>
          ))}
          {data?.items.map((p) => (
            <div key={`${p.a_index}-${p.b_index}`}>
              <Text size="xs" fw={600} c={BRAND.textPrimary}>
                Opção {p.a_index + 1} × Opção {p.b_index + 1}: {p.level_label}
              </Text>
              {p.matching.length > 0 && <Text size="xs">Igual: {p.matching.join('; ')}</Text>}
              {p.diverging.length > 0 && <Text size="xs">Muda: {p.diverging.join('; ')}</Text>}
              {p.limitations.length > 0 && (
                <Text size="xs" c={BRAND.textMuted}>
                  Limitações: {p.limitations.join('; ')}
                </Text>
              )}
            </div>
          ))}
        </Stack>
      </Collapse>
    </Stack>
  );
}
