'use client';

import { useCallback, useEffect, useRef, useState, type MutableRefObject } from 'react';
import { Alert, Box, Button, Group, Modal, Paper, Stack, Text, Title } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import type { ItemState } from '@/lib/workout-plan-template-form';
import { AdvancedItemEditor, type AdvancedViewProps } from './AdvancedItemEditor';
import { ItemEditForm, type EquipmentCardContext, type PercentCardContext } from './ItemEditForm';
import { buildItemPatch, hasPendingChanges } from './itemSidePanelState';

export type { EquipmentCardContext, PercentCardContext };

/** Grava a edição pendente no rascunho em tela; devolve `true` se aplicou algo. */
export type PanelFlush = () => boolean;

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
  /**
   * Aplicação automática (#494): grava o patch no rascunho em tela (não salva nem publica).
   * `before` é o item antes da aplicação, para o Desfazer (`buildUndoPatch`).
   */
  onApply: (slotLocalId: string, itemLocalId: string, patch: Partial<ItemState>, before: ItemState) => void;
  /** Chamado depois da confirmação no modal do painel. */
  onRemove: () => void;
  /**
   * Integração: o builder chama `flushRef.current()` antes de trocar de exercício, aba ou Lista/Grade,
   * salvar, publicar, duplicar ou "Editar este dia". Fica `null` com o painel desmontado.
   */
  flushRef?: MutableRefObject<PanelFlush | null>;
  /** Fecha o painel (Fechar aplica antes a edição pendente). */
  onClose?: () => void;
  /** #499: ação "Edição avançada" (o builder aplica a edição pendente antes); ausente = sem a ação. */
  onOpenAdvanced?: () => void;
  /** #499: presente = o mesmo rascunho é editado na vista de largura total "Edição avançada". */
  advanced?: AdvancedViewProps;
};

export function ItemSidePanel(props: Props) {
  const { selectionKey, slotLocalId, item, itemIndex, volumeMode, readOnly, onApply, flushRef, onClose } = props;
  const [base, setBase] = useState<ItemState | null>(item);
  const [draft, setDraft] = useState<ItemState | null>(item);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const keyRef = useRef(selectionKey);
  const [removeOpened, { open: openRemove, close: closeRemove }] = useDisclosure(false);

  const pending = hasPendingChanges(base, draft);

  // Nova seleção: copia o item. Mesma seleção sem pendência: ressincroniza. Com pendência (ex.: Desfazer
  // de outra aplicação), refaz a base a partir do item e mantém por cima só o que o usuário mudou.
  useEffect(() => {
    const changed = keyRef.current !== selectionKey;
    keyRef.current = selectionKey;
    if (changed || !base || !draft || !item || !hasPendingChanges(base, draft)) {
      setBase(item);
      setDraft(item);
    } else {
      setDraft({ ...item, ...buildItemPatch(base, draft) });
      setBase(item);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectionKey, item]);

  useEffect(() => {
    titleRef.current?.focus();
  }, [selectionKey]);

  // Estado mais recente para o flush síncrono: duas chamadas no mesmo tick não aplicam duas vezes.
  const latest = useRef({ base, draft });
  latest.current = { base, draft };
  const flush = useCallback<PanelFlush>(() => {
    const { base: b, draft: d } = latest.current;
    if (readOnly || !b || !d) return false;
    const patch = buildItemPatch(b, d);
    if (Object.keys(patch).length === 0) return false;
    latest.current = { base: d, draft: d };
    setBase(d);
    onApply(slotLocalId, b.localId, patch, b);
    return true;
  }, [readOnly, onApply, slotLocalId]);

  useEffect(() => {
    if (!flushRef) return;
    flushRef.current = flush;
    return () => {
      flushRef.current = null;
    };
  }, [flushRef, flush]);

  const update = (patch: Partial<ItemState>) => setDraft((d) => (d ? { ...d, ...patch } : d));
  const close = () => {
    flush();
    onClose?.();
  };

  if (!item || !draft) {
    if (props.advanced) return null;
    return (
      <Paper withBorder p="md" aria-label="Editar exercício">
        <Text size="sm" c="dimmed">Selecione um exercício na semana para editar.</Text>
      </Paper>
    );
  }

  if (props.advanced && selectionKey) {
    return (
      <AdvancedItemEditor
        {...props.advanced}
        selectionKey={selectionKey}
        item={draft}
        pending={pending}
        readOnly={readOnly}
        volumeMode={volumeMode}
        equipmentContext={props.equipmentContext}
        onUpdate={update}
      />
    );
  }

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
      {/* Rodapé fixo (fora da rolagem): Remover, estado da aplicação automática e Fechar. */}
      <Group justify="space-between" gap="xs" mt="xs" wrap="wrap">
        <Button size="xs" variant="subtle" color="red" onClick={openRemove} disabled={readOnly} aria-label="Remover item">
          Remover
        </Button>
        <Group gap="xs" wrap="wrap" justify="flex-end">
          <Text size="xs" fw={600} role="status" c={pending ? undefined : 'dimmed'} data-testid="item-side-panel-pending">
            {readOnly ? '' : pending ? 'Aplica ao sair do exercício' : '✓ Aplicado'}
          </Text>
          {props.onOpenAdvanced && (
            <Button size="xs" variant="light" onClick={props.onOpenAdvanced}>
              Edição avançada
            </Button>
          )}
          <Button size="xs" variant="default" onClick={close} disabled={!onClose}>
            Fechar
          </Button>
        </Group>
      </Group>
      <Modal opened={removeOpened} onClose={closeRemove} title="Remover exercício" centered>
        <Stack gap="md">
          <Text size="sm">Remover este exercício do dia? A remoção vai para o rascunho em tela.</Text>
          <Group justify="flex-end" gap="xs">
            <Button variant="default" onClick={closeRemove}>
              Cancelar
            </Button>
            <Button
              color="red"
              onClick={() => {
                closeRemove();
                props.onRemove();
              }}
            >
              Remover
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Paper>
  );
}
