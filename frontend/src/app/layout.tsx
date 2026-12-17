import '@mantine/core/styles.css';
import '@mantine/notifications/styles.css';
import './globals.css';

import type { Metadata, Viewport } from 'next';
import { ColorSchemeScript, mantineHtmlProps } from '@mantine/core';
import { lightThemeBootScript } from '@/lib/theme/light-theme-flag';
import { THEME_COLOR } from '@/theme';
import { Providers } from './providers';

export const metadata: Metadata = {
  title: 'MuscleFit',
  description: 'MuscleFit — AI Powered Workout',
  // App instalável ("Adicionar à Tela de Início" no iOS). Declarado no layout
  // RAIZ para valer em todas as rotas, com caminhos absolutos. Sem manifest, o
  // iOS usa a URL da página onde o atalho foi criado como start_url e o
  // diretório dela como escopo (ex.: /dashboard/), então navegar para fora
  // dele reabre a barra do Safari. O manifest fixa start_url/scope em "/".
  // Ícones gerados de public/logo.svg: `npm run icons:generate`.
  manifest: '/manifest.json',
  applicationName: 'MuscleFit',
  appleWebApp: { capable: true, title: 'MuscleFit', statusBarStyle: 'black' },
  // O favicon continua vindo de src/app/icon.svg (convenção de arquivo do Next).
  icons: { apple: [{ url: '/apple-touch-icon.png', sizes: '180x180', type: 'image/png' }] },
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  // Safe areas (notch, barra de status do PWA): so valem com `cover`; o desktop
  // nao muda (env() = 0). Header/navbar do AppShell e o shell mobile usam env().
  viewportFit: 'cover',
  // Estático no escuro (padrão); no claro o manager de esquema troca a meta no
  // cliente. Par com `media` seguiria o sistema, não o esquema do app (#559).
  themeColor: THEME_COLOR.dark,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR" {...mantineHtmlProps}>
      <head>
        <ColorSchemeScript defaultColorScheme="dark" />
        {/* Logo depois do ColorSchemeScript: flag `light-theme` desligada força
            `dark` antes da primeira pintura (#559). */}
        <script dangerouslySetInnerHTML={{ __html: lightThemeBootScript() }} />
      </head>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
