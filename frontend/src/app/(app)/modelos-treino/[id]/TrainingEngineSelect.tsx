'use client';

import { useState } from 'react';
import { Button, Group, Modal, Select, Text } from '@mantine/core';
import { ENGINE_OPTIONS, isStrengthEngine } from '@/lib/strength-set-plan';

type Props = {
  /** Motor gravado; null = ainda não informado (o catálogo do dono define o primeiro como padrão). */
  value: string | null;
  /** Há plano por série em algum item (a troca para o motor padrão o apaga). */
  hasSetPlans: boolean;
  disabled?: boolean;
  onChange: (engine: string) => void;
};

/** Seletor "Motor" do Modelo (#508). Sair do motor de força com planos pede confirmação. */
export function TrainingEngineSelect({ value, hasSetPlans, disabled, onChange }: Props) {
  const [target, setTarget] = useState<string | null>(null);
  const current = value ?? ENGINE_OPTIONS[0].code;
  const choose = (v: string | null) => {
    if (!v || v === current) return;
    if (isStrengthEngine(current) && hasSetPlans) setTarget(v);
    else onChange(v);
  };
  return (
    <>
      <Select
        label="Motor"
        mt="sm"
        data={ENGINE_OPTIONS.map((o) => ({ value: o.code, label: o.label }))}
        value={current}
        onChange={choose}
        allowDeselect={false}
        disabled={disabled}
      />
      <Modal opened={target != null} onClose={() => setTarget(null)} title="Trocar o motor do Modelo?" centered>
        <Text size="sm" mb="md">
          Os planos por série de todos os exercícios serão removidos do rascunho agora. Para desfazer, recarregue a página sem salvar.
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={() => setTarget(null)}>
            Cancelar
          </Button>
          <Button
            color="red"
            onClick={() => {
              if (target) onChange(target);
              setTarget(null);
            }}
          >
            Apagar planos e trocar
          </Button>
        </Group>
      </Modal>
    </>
  );
}
