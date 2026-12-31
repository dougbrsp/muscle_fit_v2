import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';

// Testes unitarios de libs puras (src/**/*.test.ts). Por padrao sem DOM: environment
// "node" - componentes sao verificados por `renderToStaticMarkup` (SSR). Quando o teste
// precisa de efeitos rodando (ex.: UserPicker.test.ts), o arquivo opta por jsdom com o
// docblock `// @vitest-environment jsdom` (sem testing-library). Nao participa do `next build` (output export so gera rotas de
// src/app).
export default defineConfig({
  // O tsconfig do Next usa `jsx: preserve` (o Next transforma). Aqui quem
  // transforma e o esbuild do Vite, que nao aceita `preserve` - sem isto o
  // teste de render do painel de metodologia (que importa um .tsx) quebra.
  esbuild: { jsx: 'automatic' },
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  test: {
    environment: 'node',
    // scripts/**: teste da CloudFront Function real usada no preview/smoke do export.
    include: ['src/**/*.test.ts', 'scripts/**/*.test.mjs'],
    // #732: nenhum teste alcança a rede (domínio reservado + trava do `fetch`).
    env: { NEXT_PUBLIC_API_BASE_URL: 'http://api.test.invalid' },
    setupFiles: ['./vitest.setup.ts'],
  },
});
