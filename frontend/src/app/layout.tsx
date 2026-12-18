import '@mantine/core/styles.css';
import '@mantine/notifications/styles.css';
import './globals.css';

import type { Metadata, Viewport } from 'next';
import { ColorSchemeScript, mantineHtmlProps } from '@mantine/core';
import { COLOR_SCHEME_STORAGE_KEY } from '@/lib/theme/color-scheme-manager';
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
  appleWebApp: { capable: true, title: 'MuscleFit', statusBarStyle: 'default' },
  // O favicon continua vindo de src/app/icon.svg (convenção de arquivo do Next).
  icons: { apple: [{ url: '/apple-touch-icon.png', sizes: '180x180', type: 'image/png' }] },
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  // Safe areas (notch, barra de status do PWA): so valem com `cover`; o desktop
  // nao muda (env() = 0). Header/navbar do AppShell e o shell mobile usam env().
  viewportFit: 'cover',
  // Estático no claro (padrão); `THEME_COLOR_SCRIPT` ajusta a meta antes da
  // pintura (escuro salvo ou `auto` com sistema escuro) e o manager de esquema
  // a mantém depois. Par com `media` seguiria o sistema, não o esquema do app (#559).
  themeColor: THEME_COLOR.light,
};

// Antes da pintura: lê a mesma chave do Mantine e, se o esquema efetivo for
// escuro, troca a meta `theme-color` (a estática é a do claro). Não cria meta
// (evita divergir do HTML hidratado): aplica às existentes e observa as que
// chegarem depois, até o DOMContentLoaded.
const THEME_COLOR_SCRIPT = `try{var s=localStorage.getItem(${JSON.stringify(COLOR_SCHEME_STORAGE_KEY)});` +
  `if(s==='dark'||(s==='auto'&&matchMedia('(prefers-color-scheme: dark)').matches)){` +
  `var c=${JSON.stringify(THEME_COLOR.dark)};` +
  `var a=function(e){if(e.nodeType===1&&e.tagName==='META'&&e.getAttribute('name')==='theme-color')e.setAttribute('content',c)};` +
  `document.querySelectorAll('meta[name="theme-color"]').forEach(a);` +
  `var o=new MutationObserver(function(r){r.forEach(function(x){x.addedNodes.forEach(a)})});` +
  `o.observe(document.head,{childList:true});` +
  `document.addEventListener('DOMContentLoaded',function(){o.disconnect()})}}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR" {...mantineHtmlProps}>
      <head>
        <ColorSchemeScript defaultColorScheme="light" />
        <script dangerouslySetInnerHTML={{ __html: THEME_COLOR_SCRIPT }} />
      </head>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
