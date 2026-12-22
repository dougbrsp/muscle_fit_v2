'use client';

import { ActionIcon, Box, Container, Switch, Text } from '@mantine/core';
import { IconX } from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { WM_COLOR, WORKOUT_MODE_CSS_VARS, WORKOUT_MODE_SCOPE_CLASS } from './ui/workout-mode-css-vars';
import styles from './workout-mode.module.css';

/**
 * Casca full-screen do `/modo-treino` (PR4 "uma tela"): barra fina no topo
 * ("Modo de treino" + toggle "IA por série" + sair, 44 px) com uma vaga
 * (`onHeaderSlot`) logo abaixo para a linha de progresso da execução — sem
 * card próprio —, e o conteúdo numa coluna flexível da altura da viewport
 * (`100dvh`), para o rodapé de ação de cada tela descer até o fim dela.
 */
export function WorkoutModeShell({
  aiToggle,
  speechToggle,
  onExit,
  onHeaderSlot,
  inSession,
  children,
}: {
  // Toggle "IA por série": só com sessão ativa.
  aiToggle?: { checked: boolean; onChange: (checked: boolean) => void } | null;
  // #626: "Resposta falada" (preferência no servidor), mesma regra do toggle acima.
  speechToggle?: { checked: boolean; onChange: (checked: boolean) => void; disabled?: boolean } | null;
  onExit: () => void;
  // Vaga da linha de progresso (portal da tela de execução).
  onHeaderSlot?: (element: HTMLDivElement | null) => void;
  // Com sessão, o rodapé de cada tela já respeita a safe-area: sem respiro extra.
  inSession: boolean;
  children: ReactNode;
}) {
  return (
    <Box
      className={WORKOUT_MODE_SCOPE_CLASS}
      style={{
        ...WORKOUT_MODE_CSS_VARS,
        minHeight: '100dvh',
        display: 'flex',
        flexDirection: 'column',
        background: WM_COLOR.bg,
      }}
    >
      <Box
        className={styles.shellHeader}
        style={{
          position: 'sticky',
          top: 0,
          zIndex: 10,
          paddingTop: 'env(safe-area-inset-top)',
        }}
      >
        <Container size="sm" px="md">
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, minHeight: 44 }}>
            <Text
              fw={800}
              fz={15}
              c={WM_COLOR.text}
              className="brand-gradient-text"
              style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', minWidth: 0 }}
            >
              Modo de treino
            </Text>
            <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 1, flexWrap: 'wrap', justifyContent: 'flex-end', maxWidth: '100%' }}>
              {aiToggle && (
                <Switch
                  size="sm"
                  label="IA por série"
                  color="mf"
                  checked={aiToggle.checked}
                  onChange={(event) => aiToggle.onChange(event.currentTarget.checked)}
                  styles={{ label: { fontSize: 13, paddingLeft: 6, whiteSpace: 'nowrap' } }}
                />
              )}
              {speechToggle && (
                <Switch
                  size="sm"
                  label="Voz"
                  aria-label="Resposta falada"
                  title="Lê a análise em voz alta; o texto é enviado à ElevenLabs."
                  description="Texto enviado à ElevenLabs"
                  styles={{ label: { fontSize: 13, paddingLeft: 6, whiteSpace: 'nowrap' }, description: { fontSize: 10, paddingLeft: 6, whiteSpace: 'nowrap' } }}
                  color="mf"
                  disabled={speechToggle.disabled}
                  checked={speechToggle.checked}
                  onChange={(event) => speechToggle.onChange(event.currentTarget.checked)}
                />
              )}
              <ActionIcon size={44} radius="xl" variant="subtle" color="gray" aria-label="Sair do modo de treino" onClick={onExit}>
                <IconX size={20} />
              </ActionIcon>
            </div>
          </div>
          <div ref={onHeaderSlot} />
        </Container>
      </Box>

      <Container
        size="sm"
        px="md"
        w="100%"
        style={{
          flex: '1 1 auto',
          display: 'flex',
          flexDirection: 'column',
          paddingBottom: inSession ? 0 : 'calc(env(safe-area-inset-bottom) + 24px)',
        }}
      >
        {children}
      </Container>
    </Box>
  );
}
