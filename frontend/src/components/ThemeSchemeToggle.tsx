'use client';

import { Switch, useComputedColorScheme, useMantineColorScheme } from '@mantine/core';
import { useEffect, useState } from 'react';
import { isLightThemeEnabled } from '@/lib/theme/light-theme-flag';

/**
 * Seletor "Tema claro (prévia)" (#559). Só aparece com a flag `light-theme`
 * ligada; a preferência fica no aparelho (localStorage do Mantine).
 */
export function ThemeSchemeToggle() {
  // `null` até montar: no export estático o servidor não conhece a flag.
  const [enabled, setEnabled] = useState<boolean | null>(null);
  useEffect(() => setEnabled(isLightThemeEnabled()), []);
  const { setColorScheme } = useMantineColorScheme();
  const computed = useComputedColorScheme('dark', { getInitialValueInEffect: true });

  if (!enabled) return null;
  return (
    <Switch
      size="md"
      label="Tema claro (prévia)"
      description="Vale só neste aparelho. Algumas telas ainda estão no tema escuro."
      checked={computed === 'light'}
      onChange={(event) => setColorScheme(event.currentTarget.checked ? 'light' : 'dark')}
    />
  );
}
