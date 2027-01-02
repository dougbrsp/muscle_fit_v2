'use client';

import { useState } from 'react';
import { ActionIcon, Button, Checkbox, Group, Modal, NativeSelect, NumberInput, Stack, Table, Text, TextInput } from '@mantine/core';
import { IconArrowDown, IconArrowUp, IconTrash } from '@tabler/icons-react';
import { RPE_TARGET_SCALE } from '@/lib/workout-plan-template-form';
import {
  type SetRow,
  type StrengthCluster,
  LOAD_BASIS_OPTIONS,
  SET_TYPE_OPTIONS,
  STRENGTH_LIMITS as L,
  STRENGTH_STRUCTURES,
  addSet,
  addWarmup,
  clusterShape,
  loadMode,
  moveSet,
  removeSet,
  structureRows,
  toggleCluster,
  toggleLoadMode,
} from '@/lib/strength-set-plan';
import { strengthClusterGuide } from '@/lib/workout-mode-strength';

type Props = {
  rows: SetRow[];
  onChange: (rows: SetRow[]) => void;
  /** Leitura (painel, mobile): só lista as séries. */
  readOnly?: boolean;
};

const label = (opts: readonly { code: string; label: string }[], code: string | null | undefined) =>
  opts.find((o) => o.code === code)?.label ?? code ?? '';

/** Resumo de uma série em texto (modo leitura). */
function describeRow(r: SetRow): string {
  const load = r.load_kg != null ? `${r.load_kg} kg` : `${r.load_pct ?? '—'}% ${label(LOAD_BASIS_OPTIONS, r.load_basis)}`;
  const reps = r.reps_min === r.reps_max ? `${r.reps_min}` : `${r.reps_min}-${r.reps_max}`;
  return [label(SET_TYPE_OPTIONS, r.type), `${reps} reps`, strengthClusterGuide(r.cluster), load, r.rpe != null ? `RPE ${r.rpe}` : null, r.rest_seconds != null ? `${r.rest_seconds} s` : null]
    .filter(Boolean)
    .join(' · ');
}

const num = (v: number | string): number | null => (typeof v === 'number' ? v : null);

/** Tabela do plano por série do motor de força (#508). Só desktop; o mobile usa `readOnly`. */
export function StrengthSetPlanTable({ rows, onChange, readOnly }: Props) {
  const [pending, setPending] = useState<string | null>(null);

  if (readOnly) {
    return rows.length === 0 ? (
      <Text size="sm" c="dimmed">
        Sem plano por série.
      </Text>
    ) : (
      <Stack gap={2} component="ol" style={{ margin: 0, paddingLeft: 20 }} data-testid="strength-plan-readonly">
        {rows.map((r, i) => (
          <Text key={i} size="sm" component="li">
            {describeRow(r)}
          </Text>
        ))}
      </Stack>
    );
  }

  const patch = (i: number, p: Partial<SetRow>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...p } : r)));
  const patchCluster = (i: number, p: Partial<StrengthCluster>) =>
    onChange(rows.map((r, j) => (j === i && r.cluster ? { ...r, cluster: { ...r.cluster, ...p } } : r)));
  const apply = (code: string) => (rows.length > 0 ? setPending(code) : onChange(structureRows(code)));
  const atMax = rows.length >= L.max_sets;

  return (
    <Stack gap="xs" data-testid="strength-plan-table">
      <Group gap="xs" wrap="wrap" role="group" aria-label="Estruturas prontas">
        {STRENGTH_STRUCTURES.map((s) => (
          <Button key={s.code} size="compact-sm" variant="light" onClick={() => apply(s.code)}>
            {s.label}
          </Button>
        ))}
      </Group>
      <Table.ScrollContainer minWidth={1100}>
        <Table verticalSpacing={4} horizontalSpacing={4} aria-label="Plano por série">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>#</Table.Th>
              <Table.Th>Tipo</Table.Th>
              <Table.Th>Carga</Table.Th>
              <Table.Th>Reps mín.</Table.Th>
              <Table.Th>Reps máx.</Table.Th>
              <Table.Th>Cluster</Table.Th>
              <Table.Th>RPE</Table.Th>
              <Table.Th>Descanso (s)</Table.Th>
              <Table.Th>Cadência</Table.Th>
              <Table.Th>Observação</Table.Th>
              <Table.Th>Ações</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rows.map((r, i) => {
              const kg = loadMode(r) === 'kg';
              const c = r.cluster ?? null;
              const n = i + 1;
              return (
                <Table.Tr key={i}>
                  <Table.Td>{n}</Table.Td>
                  <Table.Td>
                    <NativeSelect
                      size="xs"
                      aria-label={`Tipo da série ${n}`}
                      data={SET_TYPE_OPTIONS.map((o) => ({ value: o.code, label: o.label }))}
                      value={r.type}
                      onChange={(e) => patch(i, { type: e.currentTarget.value })}
                    />
                  </Table.Td>
                  <Table.Td>
                    <Group gap={4} wrap="nowrap">
                      {kg ? (
                        <NumberInput
                          size="xs"
                          w={90}
                          aria-label={`Carga em kg da série ${n}`}
                          suffix=" kg"
                          min={L.load_kg_min}
                          max={L.load_kg_max}
                          value={r.load_kg ?? ''}
                          onChange={(v) => patch(i, { load_kg: num(v) })}
                        />
                      ) : (
                        <>
                          <NumberInput
                            size="xs"
                            w={80}
                            aria-label={`Carga em % da série ${n}`}
                            suffix="%"
                            min={L.load_pct_min}
                            max={L.load_pct_max}
                            value={r.load_pct ?? ''}
                            onChange={(v) => patch(i, { load_pct: num(v) })}
                          />
                          <NativeSelect
                            size="xs"
                            aria-label={`Base da carga da série ${n}`}
                            data={[{ value: '', label: 'Escolha a base' }, ...LOAD_BASIS_OPTIONS.map((o) => ({ value: o.code, label: o.label }))]}
                            value={r.load_basis ?? ''}
                            onChange={(e) => patch(i, { load_basis: e.currentTarget.value })}
                          />
                        </>
                      )}
                      <Button size="compact-xs" variant="subtle" aria-label={`${kg ? 'Usar %' : 'Usar kg'} na série ${n}`} onClick={() => onChange(rows.map((x, j) => (j === i ? toggleLoadMode(x) : x)))}>
                        {kg ? 'Usar %' : 'Usar kg'}
                      </Button>
                    </Group>
                  </Table.Td>
                  {c ? (
                    // Com cluster as reps são o total do dono: só leitura, como "blocos × reps".
                    <Table.Td colSpan={2}>
                      <Text size="sm" data-testid={`strength-cluster-reps-${n}`}>
                        {clusterShape(c)} reps
                      </Text>
                    </Table.Td>
                  ) : (
                    <>
                      <Table.Td>
                        <NumberInput size="xs" w={70} aria-label={`Reps mínimas da série ${n}`} min={L.reps_min} max={L.reps_max} allowDecimal={false} inputMode="numeric" value={r.reps_min} onChange={(v) => patch(i, { reps_min: num(v) as number })} />
                      </Table.Td>
                      <Table.Td>
                        <NumberInput size="xs" w={70} aria-label={`Reps máximas da série ${n}`} min={L.reps_min} max={L.reps_max} allowDecimal={false} inputMode="numeric" value={r.reps_max} onChange={(v) => patch(i, { reps_max: num(v) as number })} />
                      </Table.Td>
                    </>
                  )}
                  <Table.Td>
                    <Group gap={4} wrap="nowrap">
                      <Checkbox size="xs" label="Cluster" aria-label={`Cluster na série ${n}`} checked={c != null} onChange={() => onChange(rows.map((x, j) => (j === i ? toggleCluster(x) : x)))} />
                      {c && (
                        <>
                          <NumberInput size="xs" w={60} aria-label={`Blocos do cluster da série ${n}`} min={L.cluster_blocks_min} max={L.cluster_blocks_max} allowDecimal={false} inputMode="numeric" value={c.blocks ?? ''} onChange={(v) => patchCluster(i, { blocks: num(v) as number })} />
                          <NumberInput size="xs" w={60} aria-label={`Reps por bloco da série ${n}`} min={L.cluster_reps_per_block_min} max={L.cluster_reps_per_block_max} allowDecimal={false} inputMode="numeric" value={c.reps_per_block ?? ''} onChange={(v) => patchCluster(i, { reps_per_block: num(v) as number })} />
                          <NumberInput size="xs" w={70} suffix=" s" aria-label={`Descanso entre blocos da série ${n}`} min={L.cluster_intra_rest_seconds_min} max={L.cluster_intra_rest_seconds_max} allowDecimal={false} inputMode="numeric" value={c.intra_rest_seconds ?? ''} onChange={(v) => patchCluster(i, { intra_rest_seconds: num(v) as number })} />
                        </>
                      )}
                    </Group>
                  </Table.Td>
                  <Table.Td>
                    <NumberInput size="xs" w={70} aria-label={`RPE da série ${n}`} min={RPE_TARGET_SCALE.min} max={RPE_TARGET_SCALE.max} step={RPE_TARGET_SCALE.step} decimalScale={1} value={r.rpe ?? ''} onChange={(v) => patch(i, { rpe: num(v) })} />
                  </Table.Td>
                  <Table.Td>
                    <NumberInput size="xs" w={80} aria-label={`Descanso da série ${n}`} min={L.rest_seconds_min} max={L.rest_seconds_max} allowDecimal={false} inputMode="numeric" value={r.rest_seconds ?? ''} onChange={(v) => patch(i, { rest_seconds: num(v) })} />
                  </Table.Td>
                  <Table.Td>
                    <TextInput size="xs" w={80} aria-label={`Cadência da série ${n}`} maxLength={L.tempo_max_len} value={r.tempo ?? ''} onChange={(e) => patch(i, { tempo: e.currentTarget.value })} />
                  </Table.Td>
                  <Table.Td>
                    <TextInput size="xs" miw={140} aria-label={`Observação da série ${n}`} maxLength={L.note_max_len} value={r.note ?? ''} onChange={(e) => patch(i, { note: e.currentTarget.value })} />
                  </Table.Td>
                  <Table.Td>
                    <Group gap={2} wrap="nowrap">
                      <ActionIcon variant="subtle" aria-label={`Subir série ${n}`} disabled={i === 0} onClick={() => onChange(moveSet(rows, i, -1))}>
                        <IconArrowUp size={16} />
                      </ActionIcon>
                      <ActionIcon variant="subtle" aria-label={`Descer série ${n}`} disabled={i === rows.length - 1} onClick={() => onChange(moveSet(rows, i, 1))}>
                        <IconArrowDown size={16} />
                      </ActionIcon>
                      <ActionIcon variant="subtle" color="red" aria-label={`Remover série ${n}`} onClick={() => onChange(removeSet(rows, i))}>
                        <IconTrash size={16} />
                      </ActionIcon>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              );
            })}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {rows.length === 0 && (
        <Text size="sm" c="dimmed">
          Nenhuma série. Escolha uma estrutura ou adicione séries.
        </Text>
      )}
      <Group gap="xs">
        <Button size="compact-sm" variant="default" disabled={atMax} onClick={() => onChange(addSet(rows))}>
          Adicionar série
        </Button>
        <Button size="compact-sm" variant="default" disabled={atMax} onClick={() => onChange(addWarmup(rows))}>
          Adicionar aquecimento
        </Button>
      </Group>
      <Modal opened={pending != null} onClose={() => setPending(null)} title="Substituir as séries?" centered>
        <Text size="sm" mb="md">
          A estrutura escolhida substitui as séries atuais deste exercício.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={() => setPending(null)}>
            Cancelar
          </Button>
          <Button
            onClick={() => {
              if (pending) onChange(structureRows(pending));
              setPending(null);
            }}
          >
            Substituir
          </Button>
        </Group>
      </Modal>
    </Stack>
  );
}
