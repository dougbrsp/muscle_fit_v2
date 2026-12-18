'use client';

import { Switch, useComputedColorScheme, useMantineColorScheme } from '@mantine/core';

/** Seletor de tema (#559): claro por padrão; a preferência fica no aparelho. */
export function ThemeSchemeToggle() {
  const { setColorScheme } = useMantineColorScheme();
  const computed = useComputedColorScheme('light', { getInitialValueInEffect: true });

  return (
    <Switch
      size="md"
      label="Tema escuro"
      description="Vale só neste aparelho."
      checked={computed === 'dark'}
      onChange={(event) => setColorScheme(event.currentTarget.checked ? 'dark' : 'light')}
    />
  );
}
