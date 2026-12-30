'use client';

import { Button } from '@mantine/core';
import { useEffect, useLayoutEffect, useRef, type ReactNode } from 'react';
import styles from '../workout-mode.module.css';
import { IconAction, type WorkoutIconAction } from './IconAction';

export type WorkoutSecondaryAction = {
  key: string;
  label: string;
  icon?: ReactNode;
  onClick: () => void;
  disabled?: boolean;
  testId?: string;
};

// useLayoutEffect no cliente (sem frame com o fallback); useEffect no prerender, sem aviso.
const useIsoLayoutEffect = typeof window === 'undefined' ? useEffect : useLayoutEffect;

/**
 * Rodapé de ação do Modo Treino: as ações de ícone explícitas (Trocar / Pular /
 * Encerrar, com legenda curta) e depois o CTA primário laranja (52 px), na
 * mesma linha quando o rótulo cabe inteiro; senão o CTA quebra para linha
 * própria abaixo dos ícones (só CSS: a ordem visual segue a do DOM).
 * Ações de texto que não são do exercício (ex.: "Pular série" das sub-etapas
 * avançadas) ficam numa linha baixa logo abaixo.
 *
 * Fica no FIM do fluxo da tela (`margin-top: auto`) e grudado no rodapé
 * (`position: sticky`) com `env(safe-area-inset-bottom)`: quando a tela cabe
 * na viewport ele não cobre nada; quando não cabe (telas muito baixas), o CTA
 * continua alcançável e só o conteúdo secundário rola por baixo dele.
 */
export function WorkoutActionBar({
  primaryLabel,
  primaryIcon,
  onPrimary,
  primaryLoading = false,
  primaryDisabled = false,
  primaryTestId,
  notice,
  iconActions = [],
  secondary = [],
}: {
  primaryLabel: string;
  primaryIcon?: ReactNode;
  onPrimary: () => void;
  primaryLoading?: boolean;
  // CTA bloqueado (dados incompletos): quem chama mostra o motivo em `notice`.
  primaryDisabled?: boolean;
  primaryTestId?: string;
  // Aviso curto logo acima do CTA (erro ao salvar, campo faltando), visível
  // junto da ação em vez de perdido no fim da tela.
  notice?: ReactNode;
  // Ações do exercício como ícone + legenda, antes do CTA.
  iconActions?: WorkoutIconAction[];
  // Ações de texto, numa linha baixa abaixo do CTA.
  secondary?: WorkoutSecondaryAction[];
}) {
  const barRef = useRef<HTMLDivElement>(null);
  // Publica a altura real da barra (inclui linha secundária, aviso e safe area)
  // no pai, para o `scroll-margin-bottom` dos campos acompanhá-la.
  useIsoLayoutEffect(() => {
    const bar = barRef.current;
    const host = bar?.parentElement;
    if (!bar || !host || typeof ResizeObserver === 'undefined') return;
    let mine = '';
    const publish = () => {
      mine = `${bar.offsetHeight}px`;
      host.style.setProperty('--wm-action-bar-h', mine);
    };
    publish();
    const observer = new ResizeObserver(publish);
    observer.observe(bar);
    return () => {
      observer.disconnect();
      // So limpa se o valor ainda for o desta barra (outra barra no mesmo pai pode ter publicado o seu).
      if (host.style.getPropertyValue('--wm-action-bar-h') === mine) host.style.removeProperty('--wm-action-bar-h');
    };
  }, []);
  return (
    <div ref={barRef} className={styles.actionBar} data-testid="workout-action-bar">
      {notice && <div className={styles.actionNotice}>{notice}</div>}
      <div className={styles.actionRow}>
        {iconActions.map((action) => (
          <IconAction key={action.key} action={action} />
        ))}
        <Button
          size="lg"
          radius="xl"
          h="auto"
          mih={52}
          px="md"
          py={6}
          leftSection={primaryIcon}
          onClick={onPrimary}
          loading={primaryLoading}
          disabled={primaryDisabled}
          className={styles.primaryCta}
          classNames={{ label: styles.primaryLabel }}
          data-testid={primaryTestId}
        >
          {primaryLabel}
        </Button>
      </div>
      {secondary.length > 0 && (
        <div className={styles.secondaryRow}>
          {secondary.map((action) => (
            <Button
              key={action.key}
              variant="subtle"
              color="gray"
              radius="xl"
              h={44}
              size="sm"
              leftSection={action.icon}
              onClick={action.onClick}
              disabled={action.disabled}
              data-testid={action.testId}
            >
              {action.label}
            </Button>
          ))}
        </div>
      )}
    </div>
  );
}
