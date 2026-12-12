'use client';

import { ActionIcon, Box, Group, SegmentedControl, Stack, Text, Title, Tooltip } from '@mantine/core';
import { IconArrowLeft, IconPencil } from '@tabler/icons-react';
import { forwardRef, useState, type ReactNode } from 'react';
import { BRAND } from '@/theme';
import { BlurCommitTextInput } from './BlurCommitInputs';
import { EDITOR_STATUS_COLOR, EDITOR_STATUS_LABEL, type EditorStatus } from './editorHeaderModel';

export type DesktopEditorTab = 'semana' | 'comparar' | 'analises' | 'config';

type Props = {
  /** Nome do modelo: o MESMO estado `name` do builder (Configurações › Geral edita o mesmo valor). */
  name: string;
  onNameCommit: (name: string) => void;
  /** O cabeçalho fica fora do `fieldset disabled`: a edição do nome respeita a leitura aqui. */
  readOnly: boolean;
  /** Texto quando o nome está vazio (modelo novo, rascunho da periodização). */
  namePlaceholder: string;
  /** Selo de versão vigente, montado pelo builder. */
  versionBadge?: ReactNode;
  status: EditorStatus;
  /** Detalhe do estado (ex.: data do rascunho), no tooltip do ponto. */
  statusDetail?: string;
  onBack: () => void;
  tab: DesktopEditorTab;
  /** O builder decide se troca já ou depois de resolver edições pendentes do painel. */
  onTabChange: (tab: DesktopEditorTab) => void;
  /** Selos de aviso (segurança, cobertura) já contados pelo builder. */
  badges?: ReactNode;
  /** Salvar rascunho / Publicar e o menu "Mais ações", com as condições do builder. */
  actions: ReactNode;
};

function StatusDot({ status, detail }: { status: EditorStatus; detail?: string }) {
  const label = EDITOR_STATUS_LABEL[status];
  return (
    <Tooltip label={detail ?? label} disabled={!detail} multiline w={280}>
      <Group gap={6} wrap="nowrap" data-testid="editor-status" data-status={status} style={{ flexShrink: 0 }}>
        <Box
          aria-hidden
          w={10}
          h={10}
          style={{ borderRadius: '50%', background: `var(--mantine-color-${EDITOR_STATUS_COLOR[status]}-6)` }}
        />
        <Text size="sm" c={BRAND.textMuted} role="status">
          {label}
        </Text>
      </Group>
    </Tooltip>
  );
}

/** Cabeçalho persistente do editor desktop (#460/#494): só apresentação; estado e handlers são do builder. */
export const DesktopEditorHeader = forwardRef<HTMLDivElement, Props>(function DesktopEditorHeader(
  {
    name,
    onNameCommit,
    readOnly,
    namePlaceholder,
    versionBadge,
    status,
    statusDetail,
    onBack,
    tab,
    onTabChange,
    badges,
    actions,
  },
  ref,
) {
  const [editingName, setEditingName] = useState(false);
  const shownName = name.trim() || namePlaceholder;
  return (
    <Box
      ref={ref}
      data-testid="desktop-editor-header"
      style={{
        position: 'sticky',
        top: 'var(--app-shell-header-offset, 0rem)',
        zIndex: 20,
        background: BRAND.bg,
        borderBottom: `1px solid ${BRAND.border}`,
        paddingBottom: 'var(--mantine-spacing-xs)',
      }}
    >
      <Stack gap="xs">
        <Group justify="space-between" align="center" wrap="wrap" gap="sm">
          <Group gap="sm" wrap="nowrap" style={{ minWidth: 0, flex: '1 1 320px' }}>
            <ActionIcon variant="light" color="brand" onClick={onBack} aria-label="Voltar">
              <IconArrowLeft size={18} />
            </ActionIcon>
            {editingName && !readOnly ? (
              // Mesmo campo com commit no blur de Configurações › Geral; Enter confirma.
              <BlurCommitTextInput
                aria-label="Nome do modelo"
                value={name}
                placeholder={namePlaceholder}
                autoFocus
                required
                style={{ flex: 1, minWidth: 0 }}
                onCommit={onNameCommit}
                onBlur={() => setEditingName(false)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') e.currentTarget.blur();
                }}
              />
            ) : (
              <Group gap={4} wrap="nowrap" style={{ minWidth: 0 }}>
                <Title
                  order={3}
                  lineClamp={2}
                  title={shownName}
                  c={name.trim() ? BRAND.textPrimary : BRAND.textMuted}
                  style={{ minWidth: 0, overflowWrap: 'anywhere' }}
                >
                  {shownName}
                </Title>
                {!readOnly && (
                  <ActionIcon
                    variant="subtle"
                    color="gray"
                    size="sm"
                    aria-label="Editar nome do modelo"
                    onClick={() => setEditingName(true)}
                  >
                    <IconPencil size={14} />
                  </ActionIcon>
                )}
              </Group>
            )}
            {versionBadge}
            <StatusDot status={status} detail={statusDetail} />
            {badges}
          </Group>
          {/* wrap: perto de 62em as ações quebram linha em vez de espremer o título. */}
          <Group gap="xs" wrap="wrap" justify="flex-end">
            {actions}
          </Group>
        </Group>
        {/* SegmentedControl (grupo de rádios): as vistas são renderizadas pelo builder, sem Tabs.Panel. */}
        <SegmentedControl
          aria-label="Vistas do editor"
          color="brand"
          w="fit-content"
          value={tab}
          onChange={(v) => onTabChange(v as DesktopEditorTab)}
          data={[
            { value: 'semana', label: 'Semana' },
            { value: 'comparar', label: 'Comparar' },
            { value: 'analises', label: 'Análises' },
            { value: 'config', label: 'Configurações' },
          ]}
        />
      </Stack>
    </Box>
  );
});
