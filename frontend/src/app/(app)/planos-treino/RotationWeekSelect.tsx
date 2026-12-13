'use client';

import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Badge, Group, Loader, Select, Text } from '@mantine/core';
import { apiFetch } from '@/lib/api';
import { canGenerateDraft } from '@/lib/workout-plan-generate-payload';
import {
  rotationReference,
  rotationReferenceText,
  rotationSourceText,
  rotationWeekOptionLabel,
  rotationWeeksPath,
  rotationWeekToSend,
  type RotationWeeksResponse,
} from '@/lib/rotation-week';
import { BRAND } from '@/theme';

/**
 * Ciclos da rotação do Modelo para o dia escolhido (#483) e a escolha do usuário (`null` = padrão).
 * Quem chama zera a escolha com `reset()` ao trocar Modelo ou dia.
 */
export function useRotationWeekChoice(templateId: string, templateSlotSequence: string, enabled = true) {
  const [choice, setChoice] = useState<number | null>(null);
  const query = useQuery({
    queryKey: ['workout-plan-template-rotation-weeks', templateId, templateSlotSequence],
    queryFn: () => apiFetch<RotationWeeksResponse>(rotationWeeksPath(templateId, templateSlotSequence)),
    enabled: enabled && canGenerateDraft(templateId),
  });
  return {
    query,
    choice,
    setChoice,
    reset: () => setChoice(null),
    /** Valor de `rotation_week` do payload (`null` = não enviar). */
    toSend: rotationWeekToSend(choice, query.data),
  };
}

type Props = {
  data: RotationWeeksResponse | null | undefined;
  isLoading?: boolean;
  isError?: boolean;
  value: number | null;
  onChange: (week: number | null) => void;
  size?: 'sm' | 'md';
};

/** Seletor do ciclo da rotação. Some sem rotação; com erro, avisa que a geração segue automática. */
export function RotationWeekSelect({ data, isLoading, isError, value, onChange, size = 'sm' }: Props) {
  if (isLoading) {
    return (
      <Group gap="xs" role="status">
        <Loader size="xs" color="brand" />
        <Text size="xs" c={BRAND.textMuted}>
          Carregando ciclos da rotação...
        </Text>
      </Group>
    );
  }
  if (isError) {
    return (
      <Text size="xs" c={BRAND.textMuted} role="status">
        Não foi possível carregar os ciclos da rotação; a ficha usa o ciclo automático.
      </Text>
    );
  }
  if (!data?.has_rotation || data.weeks.length === 0) return null;
  const defaultWeek = data.default_week;
  return (
    <Select
      size={size}
      label="Ciclo da rotação"
      description={`Padrão: ciclo ${defaultWeek}, pela sequência de dias já feitos`}
      data={data.weeks.map((w) => ({ value: String(w.week), label: rotationWeekOptionLabel(w, data.cycle_length) }))}
      value={String(value ?? defaultWeek)}
      onChange={(v) => onChange(v == null || Number(v) === defaultWeek ? null : Number(v))}
      allowDeselect={false}
      data-testid="rotation-week-select"
    />
  );
}

/** Linha "Ciclo da rotação: N" do rascunho e da ficha salva; sem `generation_audit.rotation`, nada. */
export function RotationWeekLine({ source }: { source: unknown }) {
  const ref = rotationReference(source);
  if (!ref) return null;
  const sourceText = rotationSourceText(ref.source);
  return (
    <Group gap="xs" data-testid="rotation-week-line">
      <Text size="sm" fw={600} c={BRAND.textPrimary}>
        {rotationReferenceText(ref)}
      </Text>
      {sourceText && (
        <Badge size="sm" variant="light" color={ref.source === 'user' ? 'brand' : 'gray'}>
          {sourceText}
        </Badge>
      )}
    </Group>
  );
}
