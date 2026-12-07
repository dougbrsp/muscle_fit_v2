'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Box, Button, Group, Paper, Stack, Text, Title } from '@mantine/core';
import type { ItemState } from '@/lib/workout-plan-template-form';
import { ItemEditForm, type EquipmentCardContext, type PercentCardContext } from './ItemEditForm';
import { buildItemPatch, canApply, hasPendingChanges, resolveLeave, type LeaveChoice } from './itemSidePanelState';

export type { EquipmentCardContext, PercentCardContext };

/** Pedido de troca/fechamento vindo da integração (clique na Semana). */
export type LeaveRequest = { onProceed: () => void; onCancel: () => void };

type Props = {
  /** `itemKey(slotLocalId, itemLocalId)`: ao mudar, a cópia é refeita a partir de `item`. */
  selectionKey: string | null;
  slotLocalId: string;
  item: ItemState | null;
  itemIndex: number;
  /** Decide o card; vem do builder. */
  volumeMode: 'equipment_series' | 'percent_budget';
  equipmentContext: EquipmentCardContext;
  percentContext: PercentCardContext;
  readOnly: boolean;
  /** Grava o patch no rascunho em tela (updateItem); não salva nem publica. */
  onApply: (slotLocalId: string, itemLocalId: string, patch: Partial<ItemState>) => void;
  onRemove: () => void;
  /** Avisa a integração se há pendência (para decidir se intercepta a troca). */
  onPendingChange?: (pending: boolean) => void;
  /**
   * Integração: com pendência, ao tentar trocar de seleção ou fechar, passe aqui `{onProceed, onCancel}`.
   * Sem pendência o painel chama `onProceed` na hora; com pendência mostra Aplicar/Descartar/Voltar e
   * chama `onProceed` (Aplicar/Descartar) ou `onCancel` (Voltar). Limpe o pedido nos dois casos.
   */
  leaveRequest?: LeaveRequest | null;
  /** Fecha o painel (Cancelar descarta a cópia e chama isto, se informado). */
  onClose?: () => void;
};

export function ItemSidePanel(props: Props) {
  const { selectionKey, slotLocalId, item, itemIndex, volumeMode, readOnly, onApply, onPendingChange, leaveRequest, onClose } = props;
  const [base, setBase] = useState<ItemState | null>(item);
  const [draft, setDraft] = useState<ItemState | null>(item);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const keyRef = useRef(selectionKey);

  const pending = hasPendingChanges(base, draft);

  // Nova seleção: copia o item. Mesma seleção: só ressincroniza se não há edição pendente.
  useEffect(() => {
    const changed = keyRef.current !== selectionKey;
    keyRef.current = selectionKey;
    if (changed || !hasPendingChanges(base, draft)) {
      setBase(item);
      setDraft(item);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectionKey, item]);

  useEffect(() => {
    titleRef.current?.focus();
  }, [selectionKey]);

  useEffect(() => {
    onPendingChange?.(pending);
  }, [pending, onPendingChange]);

  const apply = useCallback(() => {
    if (!base || !draft || !item) return;
    onApply(slotLocalId, item.localId, buildItemPatch(base, draft));
    setBase(draft);
  }, [base, draft, item, onApply, slotLocalId]);

  // Sem pendência a troca segue direto.
  useEffect(() => {
    if (leaveRequest && !pending) leaveRequest.onProceed();
  }, [leaveRequest, pending]);

  const applyConfirmRef = useRef<HTMLButtonElement>(null);
  const confirmingNow = !!leaveRequest && pending;
  useEffect(() => {
    if (confirmingNow) applyConfirmRef.current?.focus();
  }, [confirmingNow]);

  const choose = (choice: LeaveChoice) => {
    if (!leaveRequest) return;
    const d = resolveLeave(choice);
    if (d.apply && !readOnly) apply();
    if (choice === 'discard') setDraft(base);
    if (d.proceed) leaveRequest.onProceed();
    else leaveRequest.onCancel();
  };

  const update = (patch: Partial<ItemState>) => setDraft((d) => (d ? { ...d, ...patch } : d));
  const cancel = () => {
    setDraft(base);
    onClose?.();
  };

  if (!item || !draft) {
    return (
      <Paper withBorder p="md" aria-label="Editar exercício">
        <Text size="sm" c="dimmed">Selecione um exercício na semana para editar.</Text>
      </Paper>
    );
  }

  const confirming = !!leaveRequest && pending;

  return (
    <Paper
      withBorder
      radius="md"
      p="sm"
      component="section"
      aria-labelledby="item-side-panel-title"
      // Rolagem própria: o painel rola separado da lista; sem largura fixa para não espremer os campos.
      style={{ display: 'flex', flexDirection: 'column', maxHeight: '100%', minWidth: 0, width: '100%' }}
    >
      <Title order={4} id="item-side-panel-title" ref={titleRef} tabIndex={-1} mb="xs" style={{ outline: 'none' }}>
        Editar exercício
      </Title>
      {readOnly && (
        <Alert color="gray" mb="xs">Somente leitura: não é possível editar este exercício.</Alert>
      )}
      {confirming && (
        <Paper
          withBorder
          p="sm"
          mb="xs"
          role="alertdialog"
          aria-labelledby="item-side-panel-confirm-title"
          aria-describedby="item-side-panel-confirm-desc"
          style={{ borderColor: 'var(--mantine-color-yellow-6)' }}
        >
          <Stack gap="xs">
            <Text size="sm" fw={600} id="item-side-panel-confirm-title">Alterações não aplicadas</Text>
            <Text size="sm" id="item-side-panel-confirm-desc">Este exercício tem alterações pendentes. O que fazer antes de sair?</Text>
            <Group gap="xs">
              <Button size="xs" ref={applyConfirmRef} disabled={readOnly} onClick={() => choose('apply')}>Aplicar</Button>
              <Button size="xs" variant="light" color="red" onClick={() => choose('discard')}>Descartar</Button>
              <Button size="xs" variant="default" onClick={() => choose('back')}>Voltar</Button>
            </Group>
          </Stack>
        </Paper>
      )}
      <Box style={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
        {/* fieldset desabilita todos os campos nativos em leitura, como no builder. */}
        <fieldset disabled={readOnly} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
          <ItemEditForm
            key={selectionKey ?? ''}
            item={draft}
            itemIndex={itemIndex}
            volumeMode={volumeMode}
            equipmentContext={props.equipmentContext}
            percentContext={props.percentContext}
            readOnly={readOnly}
            onUpdate={update}
          />
        </fieldset>
      </Box>
      {/* Rodapé fixo (fora da rolagem): remover, pendência, Cancelar e Aplicar. */}
      <Group justify="space-between" gap="xs" mt="xs" wrap="wrap">
        <Button size="xs" variant="subtle" color="red" onClick={props.onRemove} disabled={readOnly} aria-label="Remover item">
          Remover
        </Button>
        <Group gap="xs" wrap="wrap" justify="flex-end">
          <Text size="xs" fw={600} role="status" data-testid="item-side-panel-pending">
            {pending ? 'Alterações não aplicadas' : ''}
          </Text>
          <Button size="xs" variant="default" onClick={cancel} disabled={readOnly && !onClose}>Cancelar</Button>
          <Button size="xs" onClick={apply} disabled={!canApply(base, draft, readOnly)}>Aplicar</Button>
        </Group>
      </Group>
    </Paper>
  );
}
