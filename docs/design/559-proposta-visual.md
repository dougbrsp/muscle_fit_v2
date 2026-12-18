# 559 - Proposta visual: tema claro "Porcelana e Brasa" (fase 1)

> Histórico (decisões do usuário em 18/12, registradas na #559): o fundo passou de bege ("Porcelana") para cinza neutro (PR #571), ganhou mais profundidade com manchas azul-ardósia (PR #573) e os vidros ficaram mais transparentes (PR #574). O claro virou o padrão do app ([ADR 0080](../adr/0080-tema-claro-padrao.md)). Os valores de tokens abaixo são os atuais; o nome "Porcelana" e os tons quentes (`#F5F2ED`, `#EDE8E1`, `rgba(26,23,20)`) são só histórico da fase 1. Fonte da verdade dos valores: `frontend/src/theme.ts` (`LIGHT_TOKENS`).

Issue: #559. Fase 1 entrega proposta, tokens e mockups. O app não muda nesta fase.
Mockups: `docs/design/559-mockups/index.html` (abrir no navegador; HTML e CSS autocontidos, sem rede).
Inventário de paridade: `docs/design/559-inventario-telas.md`.

## 1. Direção

- Base clara e quente ("porcelana"), não branco puro: reduz o brilho e deixa o vidro aparecer.
- A identidade vem do gradiente do logo (#FF9500 para #E8451C). Ele aparece em pouca área: marca, anel de progresso, indicador de item ativo e realces de gráfico. A ação primária usa a variante escura "brasa", que passa AA com rótulo branco.
- Vidro (liquid glass) só em camadas de navegação e em cartões de destaque, sobre um fundo com duas manchas de cor suaves. O conteúdo denso (listas, tabelas, Modo Treino) usa superfície opaca.
- Números são o herói: dígitos tabulares, peso 700 e tinta quase preta. O laranja não colore números de carga, série ou macro.
- Os cantos e o itálico condensado do wordmark aparecem só no nome "MuscleFit" e nos títulos de tela grandes (itálico 800), como assinatura esportiva sem poluir o resto.

## 2. Tokens

Prefixo `--mf-`. Os mesmos valores estão no `:root` de cada mockup.

### 2.1 Fundo e camadas

| Token | Valor | Uso |
|---|---|---|
| `bg` | `#F2F3F5` | Fundo da aplicação (cinza neutro; era `#F5F2ED`) |
| `bg-blob-a` | `radial-gradient(… rgba(51,65,85,0.07) …)` | Mancha azul-ardósia atrás do topo (fixa, não rola; eram manchas laranja e vermelha) |
| `bg-blob-b` | `radial-gradient(… rgba(51,65,85,0.09) …)` | Mancha azul-ardósia no canto oposto |
| `surface` | `#FFFFFF` | Camada 1 opaca: cartões de lista, tabelas, Modo Treino |
| `surface-hover` | `#F8F9FA` | Hover de item e linha esmaecida (era `#FAF8F5`) |
| `surface-muted` | `#F5F6F8` | Fundo de controle -/+ e bloco neutro (era `#F7F4F0`) |
| `surface-sunken` | `#E9ECEF` | Poços: trilho de barra, campo desabilitado, fundo de segmentado (era `#EDE8E1`) |
| `surface-raised` | `#FFFFFF` + `shadow-md` | Camada 2: cartão em evidência, menu |
| `overlay` | `rgba(17,24,39,0.32)` | Véu atrás de modal e folha |

### 2.2 Vidro

| Token | Valor | Blur | Uso |
|---|---|---|---|
| `glass` | `rgba(255,255,255,0.45)` | `blur(24px) saturate(150%)` | Cartões de destaque estáticos (poucos por tela); era 0,50 (0,64 na fase 1) |
| `glass-strong` | `rgba(255,255,255,0.58)` | `blur(24px) saturate(160%)` | Cabeçalho, sidebar, barra inferior, modal, folha; era 0,68 (0,80 na fase 1) |
| `glass-solid` | `#F8F9FA` | nenhum | Substituto opaco do vidro (Modo Treino, listas longas, `prefers-reduced-transparency`, sem suporte a `backdrop-filter`) |

Cor efetiva do vidro no código (`LIGHT_TOKENS.glassEffective` em `frontend/src/theme.ts`, PR #574): `#EEF0F2`, o pior caso do vidro (`glass` a 0,45) sobre a mancha cinza do canto inferior; é distinta de `glassSolid` (`#F8F9FA`). Os valores `#FCF3E6`, `#FDF8F1` e `#F7DEB9` da fase 1 (vidro sobre mancha laranja) são históricos; a tabela de contraste da seção 3 foi recalculada em 18/12 sobre os tokens atuais.

### 2.3 Bordas luminosas

| Token | Valor |
|---|---|
| `border-glass` | `1px solid rgba(255,255,255,0.72)` |
| `highlight-top` | `inset 0 1px 0 rgba(255,255,255,0.95)` (brilho na aresta superior) |
| `hairline` | `rgba(17,24,39,0.08)` (separador e contorno de cartão opaco) |
| `border-input` | `#828A92` (era `#8F867D`; componente de UI pede 3:1 sobre `bg`) |
| `ring-focus` | `0 0 0 2px #FFFFFF, 0 0 0 4px #C2410C` |

### 2.4 Sombras em camadas

| Token | Valor |
|---|---|
| `shadow-sm` | `0 1px 2px rgba(17,24,39,0.06)` |
| `shadow-md` | `0 1px 2px rgba(17,24,39,0.05), 0 8px 24px -8px rgba(17,24,39,0.14)` |
| `shadow-lg` | `0 2px 4px rgba(17,24,39,0.05), 0 24px 48px -16px rgba(17,24,39,0.22)` |
| `shadow-glow` | `0 8px 20px -6px rgba(232,69,28,0.45)` (só no botão primário) |

### 2.5 Marca e escala de laranja

| Token | Valor | Regra |
|---|---|---|
| `grad-brand` | `linear-gradient(135deg, #FF9500 0%, #E8451C 100%)` | Marca, anel de progresso, indicador ativo, áreas de gráfico. Nunca atrás de texto. |
| `grad-action` | `linear-gradient(135deg, #C84A0B 0%, #C2360F 100%)` | Botão primário com rótulo #FFFFFF (4,73 e 5,49). O `white` do tema (#F5F5F5) dá 4,33:1 em #C84A0B e não serve. |
| `orange-50` | `#FFF4E6` | Fundo de seleção e de chip de marca |
| `orange-100` | `#FFE6C7` | Hover de seleção |
| `orange-200` | `#FFD09A` | |
| `orange-300` | `#FFB55E` | |
| `orange-400` | `#FF9F2E` | |
| `orange-500` | `#FF9500` | Cor do logo. Só superfície e ícone grande, nunca texto (2,20 sobre branco) |
| `orange-600` | `#EE7A0A` | Traço de gráfico com marcador |
| `orange-700` | `#C2410C` | Texto e link laranja (5,18 branco; 4,64 `bg`); `primaryShade` claro |
| `orange-800` | `#9A3412` | Texto laranja sobre tinta laranja ou `surface-sunken` |
| `orange-900` | `#6E260C` | Texto de chip de marca forte |

O `#FF9500` puro não é texto. Texto laranja usa `orange-700`, ou `orange-800` sobre `orange-50/100` e `surface-sunken`.

### 2.6 Tinta (texto)

| Token | Valor | Uso |
|---|---|---|
| `ink` | `#1A1D21` | Texto principal e números (era `#1A1714`) |
| `ink-2` | `#495057` | Texto secundário (era `#5B5550`) |
| `ink-3` | `#5C636A` | Legenda e rótulo de eixo (mínimo permitido; era `#6B645D`) |

### 2.7 Estados

Cada estado tem cor de texto, tinta de fundo e ícone próprio. A cor nunca vem sozinha.

| Estado | Texto | Fundo | Ícone | Forma |
|---|---|---|---|---|
| Sucesso | `#167A45` | `#E6F4EC` | círculo com check | rótulo "Concluída", "Salvo" |
| Erro | `#B42318` | `#FDECEA` | triângulo com ! | rótulo + ação "Tentar de novo" |
| Alerta | `#8A5A00` | `#FFF3D1` | losango com ! | rótulo "Atenção" |
| Informação | `#1D5FBF` | `#E8F0FC` | círculo com i | rótulo |
| Marca/seleção | `#9A3412` | `#FFF4E6` | check ou ponto | contorno 1,5 px `orange-700` |

### 2.8 Raios

`xs 6px`, `sm 10px` (chip, campo), `md 14px` (botão, item de lista), `lg 20px` (cartão), `xl 28px` (folha, modal, painel de vidro), `pill 999px` (segmentado, selo).

### 2.9 Tipografia

Família: Inter, a mesma do app hoje (decisão de 17/12), com a pilha de sistema de fallback. Os mockups usam a fonte de sistema só para não depender de rede. Números com `font-variant-numeric: tabular-nums`.

| Token | Tamanho / altura / peso | Uso |
|---|---|---|
| `display` | 34 / 40 / 800 itálico, `letter-spacing -0.02em` | Título de tela no desktop |
| `title-m` | 28 / 34 / 800 itálico | Título de tela no mobile |
| `h1` | 26 / 32 / 750 | Título de tela |
| `h2` | 18 / 24 / 700 | Título de cartão |
| `h3` | 15 / 22 / 650 | Subtítulo |
| `body` | 15 / 22 / 400 | Texto (16 nos campos em `pointer: coarse`, regra M26 mantida) |
| `small` | 13 / 18 / 500 | Rótulo, legenda |
| `micro` | 12 / 16 / 600, `uppercase`, `letter-spacing 0.06em` | Sobrelinha |
| `num-xl` | 44 / 44 / 750 tabular | Carga e reps no Modo Treino |
| `num-lg` | 28 / 32 / 700 tabular | Métrica de cartão |
| `num-md` | 18 / 24 / 650 tabular | Número em lista |

### 2.10 Espaçamento

Base 4: `1 4px`, `2 8px`, `3 12px`, `4 16px`, `5 20px`, `6 24px`, `8 32px`, `10 40px`, `14 56px`. Padding de cartão 20 (desktop) e 16 (mobile); gap entre cartões 16; margem de tela 32 (desktop) e 16 (mobile). Alvo de toque mínimo 44 px no mobile (botão pequeno, ícone e segmentado sobem para 44), 48 px no Modo Treino. No desktop, botão pequeno 36 e ícone 40 (ponteiro fino).

### 2.11 Movimento

| Token | Valor | Uso |
|---|---|---|
| `dur-fast` | 120 ms | Hover, pressionar, foco |
| `dur-base` | 200 ms | Troca de aba, abrir menu, expandir |
| `dur-slow` | 320 ms | Modal, folha, troca de tela |
| `ease-standard` | `cubic-bezier(0.2, 0.8, 0.2, 1)` | Padrão |
| `ease-emphasized` | `cubic-bezier(0.3, 1.25, 0.5, 1)` | Entrada de folha e confirmação de série (leve sobressalto) |

Microinterações: botão desce 1 px e perde parte da sombra ao pressionar; chip de estado entra com fade de 120 ms; anel de progresso anima o traço em 320 ms. Deslocamento só por `transform`; transições de cor, sombra e opacidade usam as durações acima; o skeleton anima `background-position` apenas enquanto carrega. Com `prefers-reduced-motion: reduce`, todas as durações viram 0,01 ms e não há deslocamento; o estado final aparece direto.

## 3. Contraste (WCAG 2.x, calculado)

Razões calculadas pela fórmula de luminância relativa do WCAG com script node, a partir dos valores de `LIGHT_TOKENS` e das tintas e estados de `frontend/src/theme.ts`. Vidro calculado sobre a cor efetiva `glassEffective` (`#EEF0F2`: `glass` a 0,45 sobre o centro da mancha B, o pior caso).

Nota: recalculada em 18/12 sobre os tokens atuais (`bg` `#F2F3F5`, `surface-sunken` `#E9ECEF`, tintas `#1A1D21`, `#495057`, `#5C636A`). Fundos usados: branco (`surface`), `bg`, vidro efetivo `#EEF0F2`, `surface-sunken`.

| Texto | Superfície | Razão | AA texto normal (4,5) |
|---|---|---|---|
| `ink` #1A1D21 | branco | 16,91 | passa |
| `ink` | `bg` #F2F3F5 | 15,23 | passa |
| `ink` (números) | `glass` efetivo #EEF0F2 | 14,80 | passa |
| `ink` | `surface-sunken` #E9ECEF | 14,26 | passa |
| `ink-2` #495057 | branco / `bg` / `glass` efetivo | 8,18 / 7,36 / 7,16 | passa |
| `ink-2` | `surface-sunken` | 6,90 | passa |
| `ink-3` #5C636A | branco / `bg` / `glass` efetivo | 6,09 / 5,49 / 5,33 | passa |
| `ink-3` | `surface-sunken` | 5,14 | passa |
| `ink-3` | `glass-strong` (0,58) sobre `bg` #FAFAFB / sobre mancha B #F2F3F5 | 5,84 / 5,49 | passa |
| `orange-700` #C2410C | branco / `bg` / `glass` efetivo | 5,18 / 4,66 / 4,53 | passa (vidro com folga de 0,03) |
| `orange-700` | `surface-sunken` | 4,37 | FALHA: usar `orange-800` (6,16) |
| `orange-700` | `orange-100` #FFE6C7 | 4,29 | FALHA: usar `orange-800` (6,05) |
| `orange-800` #9A3412 | `orange-50` #FFF4E6 | 6,73 | passa |
| branco | `grad-action` (#C84A0B / #C2360F) | 4,73 / 5,49 | passa nos dois extremos |
| branco | `grad-brand` (#FF9500 / #E8451C) | 2,20 / 3,96 | FALHA: gradiente do logo nunca leva texto |
| `ink` | #FF9500 | 7,69 | passa (chip de marca com texto escuro, se preciso) |
| sucesso #167A45 | branco / tinta #E6F4EC / `bg` / `glass` efetivo | 5,38 / 4,74 / 4,84 / 4,71 | passa |
| sucesso | `surface-sunken` | 4,54 | passa (margem de 0,04) |
| erro #B42318 | branco / tinta #FDECEA / `bg` / `glass` efetivo | 6,57 / 5,75 / 5,92 / 5,75 | passa |
| alerta #8A5A00 | branco / tinta #FFF3D1 / `bg` / `glass` efetivo | 5,93 / 5,36 / 5,34 / 5,19 | passa |
| informação #1D5FBF | branco / tinta #E8F0FC / `bg` / `glass` efetivo | 6,10 / 5,32 / 5,50 / 5,34 | passa |

Mínimo por fundo: branco 5,18 (`orange-700`); `bg` 4,66 (`orange-700`); vidro efetivo 4,53 (`orange-700`); `surface-sunken` 4,37 (`orange-700`, já proibido ali). Nenhuma combinação em uso fica abaixo de 4,5; as linhas FALHA são combinações proibidas.

Cabeçalho e navegação (`glass-strong`, 0,58): o vidro é translúcido, então a razão de `ink-3` depende do que rola atrás. Sobre `bg` ou mancha B passa (5,84 / 5,49); com um cartão branco atrás, 6,09. Com a cor primária (#C2410C) sob o vidro, o fundo composto é #E5AF99 e `ink-3` cai para 3,18 (`ink` 8,82); com superfície escura (`ink`) atrás, 2,33 (`ink` 6,46). O blur dilui esses casos (24 px no desktop; o shell mobile usa 18 px, dentro do orçamento de 24 px) (um bloco pequeno não domina a média), mas `ink-3` não tem garantia sobre conteúdo saturado ou escuro rolando atrás; por isso `glass-strong` não desce de 0,58 e rótulos de navegação usam `ink-2` ou `ink`.

Não texto (3:1): `border-input` #828A92 sobre `bg` 3,15; anel de foco `orange-700` sobre `bg` 4,66; traço de gráfico `#E8451C` sobre `bg` 3,57. O `#FF9500` como traço fino (1,98) só entra com marcador e rótulo direto, nunca como única distinção. Os estados antigos do Modo Treino (`#FFCA28`, `#32D483`) foram feitos para fundo escuro e não servem no claro.

## 4. Componentes base

Todos aparecem em `index.html` e nas telas.

- **Cartão**: `surface` opaco, `radius-lg`, `hairline` + `shadow-sm`. Variante `glass` (destaque, no máximo 2 por viewport) com `border-glass`, `highlight-top` e `shadow-md`. Cabeçalho com sobrelinha `micro` + `h2` e ação à direita.
- **Botão primário**: `grad-action`, branco 15/600, altura 44 (48 no Modo Treino), `radius-md`, `shadow-glow`. Pressionado: `translateY(1px)`, sombra menor. Desabilitado: `surface-sunken` + `ink-3` + cursor padrão (nunca só opacidade).
- **Botão secundário**: `surface` + borda 1 px `border-input`, texto `ink`. **Fantasma**: sem fundo, texto `orange-700`, fundo `orange-50` no hover. **Destrutivo**: texto branco sobre `#B42318` (6,57), sempre com confirmação como hoje.
- **Campo**: altura 44, `surface`, borda `border-input`, `radius-sm`; rótulo `small` acima, ajuda `ink-3`, erro com ícone + texto `#B42318` abaixo e borda vermelha 2 px. Foco: `ring-focus`. Campo numérico do Modo Treino: número `num-xl`, botões -/+ de 48 px.
- **Aba / segmentado**: trilho `surface-sunken` `radius-pill`; aba ativa é uma pílula `surface` com `shadow-sm` e texto `ink` 600 (forma + peso, não só cor). Abas de página: sublinhado 2 px `grad-brand` + peso 600.
- **Modal / folha**: `glass-strong` sobre `overlay`, `radius-xl`, `shadow-lg`; folha mobile com alça. Entra com `dur-slow` `ease-emphasized`. No Modo Treino, o modal usa `glass-solid`.
- **Gráfico**: SVG, grade `hairline`, eixo `ink-3` 12 px. Série principal: traço `#E8451C` 2,5 px + área `grad-brand` a 14%. Séries extras distinguidas por tracejado, marcador e rótulo direto no fim da linha. Meta como faixa `orange-50` com rótulo.
- **Chip de estado**: `radius-pill`, altura 24, ícone 12 + texto 12/600, cores da 2.7.
- **Navegação**: sidebar desktop em `glass-strong` com item ativo = pílula `orange-50`, barra 3 px `grad-brand` à esquerda e texto `orange-800` 600; barra inferior mobile em `glass-strong` com ícone de traço mais forte + rótulo + ponto `grad-brand`.

## 5. Mapeamento para o Mantine (fase 2)

Versão instalada: `@mantine/core` 7.17, `ColorSchemeScript defaultColorScheme="dark"` em `app/layout.tsx`, `defaultColorScheme="dark"` em `providers.tsx`.

**`theme.ts`**
- Não alterar `BRAND` nem `WORKOUT_MODE_TOKENS`: o teste `test_cores_sao_os_tokens_reais_do_theme_ts` lê `BRAND` para o prompt dos cards ilustrados. Os tokens claros entram num export novo (`LIGHT_TOKENS`).
- Nova tupla `brandLight` com a escala 2.5 (`orange-50` a `orange-900`) e cor virtual `mf = virtualColor({ name: 'mf', light: 'brandLight', dark: 'brand' })`; `primaryColor: 'mf'`. Assim o tema escuro continua com a tupla de hoje.
- `primaryShade: { light: 7, dark: 8 }` (8 é o efetivo de hoje no escuro, padrão do Mantine; `#C2410C` no claro dá 5,18 com rótulo #FFFFFF).
- Raios e sombras **não** entram no `createTheme` (implementado na fase 2.0): `theme.radius` e `theme.shadows` valem para os dois esquemas e mudariam o escuro. O tema mantém o padrão do Mantine e o bloco `light` do `cssVariablesResolver` sobrescreve `--mantine-radius-xs..xl` (6/10/14/20/28 px) e `--mantine-shadow-xs..xl` (2.4). `spacing` e `fontSizes` ficam como estão; a escala 2.9/2.10 entra tela a tela na migração. `other.motion` tem as durações e easings da 2.11, publicadas como `--mf-dur-*` e `--mf-ease*`.
- `cssVariablesResolver` publica `--mf-*` com valores diferentes em `light` e `dark` (as mesmas chaves nos dois; o teste confere). No escuro, cada variável aponta para o valor que o componente já usa hoje (`--mf-bg` = `#0A0A0A`, `--mf-surface` = `#1C1C1C`…). Isso permite migrar um componente de `BRAND.x` para `var(--mf-x)` sem mudar nada no escuro. No claro ele também sobrescreve `--mantine-color-body` (`bg`), `--mantine-color-text` (`ink`), `--mantine-color-white` (#FFFFFF, rótulo de componente `filled`), `dimmed`/`placeholder` (`ink-3`), `anchor` (`orange-700`), `error` e `default*` (`surface` + `border-input`).
- `components`: cada um ganha só uma classe `mf-*` (`Button` ganha `mf-button-primary` quando é `filled` na cor primária, `mf` ou `brand` explícito). As regras dessas classes ficam em `globals.css`, escopadas em `[data-mantine-color-scheme='light']`; o escuro não tem regra e fica idêntico por construção. Button primário: `grad-action` + rótulo #FFFFFF + `shadow-glow` (o hover do Mantine usa `background-color`, então no claro o hover troca o gradiente por `mf-8` sólido); Card: raio `lg`, `hairline`, `shadow-sm` via `--paper-radius`/`--paper-shadow` (as props `radius`/`shadow` continuam vencendo); inputs: altura 44, fundo `surface`; SegmentedControl: trilho `surface-sunken` e pílula `surface` com sombra; Tabs: aba ativa com peso 600; Modal/Drawer: `glass-strong` sobre `overlay`, sem blur com `prefers-reduced-transparency` ou sem suporte; Badge, Tooltip (`ink`) e Notification (`surface`, `hairline`, `shadow-lg`).
- `globals.css`: `var(--mf-bg)`/`var(--mf-ink)` no lugar de `#0a0a0a`/`#f5f5f5` (com fallback igual ao de hoje); no claro, as manchas `blob-a`/`blob-b` num `body::before` fixo com `pointer-events: none` (o fundo passa para o `html` e o `body` fica transparente). `.brand-gradient-text` continua, mas no claro só em título grande (o gradiente sobre claro dá 1,97 a 3,55: só decorativo, com texto real acessível).
- Mobile: `mobile/css-vars.ts` passa a emitir `--m-x: var(--mf-m-x, <valor escuro de MOBILE_TOKENS>)`. O resolver publica `--mf-m-*` só no claro. O shell e os portais continuam aplicando `MOBILE_CSS_VARS` inline, sem mudança, e o escuro cai no fallback de hoje. `MOBILE_TOKENS` continua literal (há consumidores em JS que concatenam hex).

**Chave de tema: valido a sua proposta, com dois ajustes.**
- Chave = `colorScheme` do Mantine (`light`/`dark`) mais a preferência do usuário salva no aparelho (o `localStorageColorSchemeManager` que o Mantine já usa), com `dark` como padrão até a paridade. O `ColorSchemeScript` já existe no `layout.tsx` e evita piscar no export estático.
- Ajuste 1: o seletor "Tema claro (prévia)" fica atrás de uma flag (como `useMobileUi`), visível só para quem testa, até todas as telas da fase em curso estarem migradas. Motivo: 243 arquivos usam `BRAND.`/`WORKOUT_MODE_TOKENS` e 25 arquivos têm 132 hex soltos; uma tela não migrada ficaria escura dentro do tema claro.
- Ajuste 2: a preferência é por aparelho na fase 2 (sem backend). Levar para o perfil do usuário só depois da paridade, se o usuário quiser, porque exigiria coluna nova e migração.
- `themeColor`: implementado diferente do previsto. Um par com `media: (prefers-color-scheme)` seguiria o sistema, não o esquema do app (sistema claro daria barra clara sobre o app escuro). O `layout.tsx` mantém o valor escuro estático e o manager de esquema troca o `<meta name="theme-color">` no cliente (`THEME_COLOR` no `theme.ts`). O `manifest` do PWA segue escuro até a virada do padrão.
- Flag (histórico da fase 1; removida pelo [ADR 0080](../adr/0080-tema-claro-padrao.md)): `lib/theme/light-theme-flag.ts` (hoje `color-scheme-manager.ts`), no padrão de `lib/mobile/flags.ts`. Precedência: query `?tema-claro=1|0` (persistida), `localStorage['musclefit.flag.light-theme']` (`on`/`off`), `NEXT_PUBLIC_LIGHT_THEME`. Com a flag desligada o app fica escuro mesmo com preferência `light` salva: um script inline logo depois do `ColorSchemeScript` força `dark` antes da primeira pintura, e o `colorSchemeManager` do `MantineProvider` (sobre o `localStorageColorSchemeManager`) devolve `dark`. A preferência salva é preservada.

### 5.1 Decisões do usuário (17/12, registradas na #559)

- A fonte Inter continua.
- As cores seguem o guia da marca (#FF9500 → #E8451C), não os stops do `logo.svg`.
- O logo ganha uma variante clara com o "FIT" escuro: `frontend/public/logo-light.svg` (prata do original virou tinta `#1A1714` com o mesmo relevo; os gradientes foram reinterpolados entre #FF9500 e #E8451C).

### 5.2 Como escolher o tema (a prévia deixou de existir)

A chave de prévia (`light-theme`, `?tema-claro` e `NEXT_PUBLIC_LIGHT_THEME`) foi removida na fase 2.8 (18/12). As descrições da flag e do `light-theme-flag.ts` na seção 5 são histórico da fase 2.0; o arquivo foi renomeado para `color-scheme-manager.ts` (#582) e guarda só o `themeColorSchemeManager`, que também acompanha a troca de tema do sistema com `auto`. O `theme-color` do escuro salvo (ou `auto` com sistema escuro) é ajustado antes da pintura por um script inline em `app/layout.tsx`.

1. Sem preferência salva, o app abre no claro.
2. Para usar o escuro, vá em Perfil e ligue "Tema escuro". A escolha fica salva no aparelho (`mantine-color-scheme-value`) e vence o padrão.
3. Para voltar ao padrão em testes, apague essa chave do `localStorage`.

Mecanismo e consequências: [ADR 0080](../adr/0080-tema-claro-padrao.md).

## 6. Regra de desempenho do blur

Permitido (`backdrop-filter`):
- cabeçalho e sidebar desktop, barra inferior e cabeçalho mobile (o shell mobile usa `saturate(160%) blur(18px)`, abaixo do teto de 24 px; rótulos do cabeçalho e da barra usam `ink-2`);
- modal e folha fora do Modo Treino (ficam paradas sobre o conteúdo);
- até 2 cartões de destaque estáticos por viewport (Início: treino de hoje; Nutrição: meta do dia).

Proibido (usa `glass-solid` ou `surface`):
- todo o Modo Treino, incluindo cabeçalho, modais e temporizadores (hoje `WorkoutModeShell` usa `blur(10px)`: sai no claro);
- itens de lista, linhas de tabela e qualquer elemento repetido (refeições, sessões, exercícios do plano, histórico);
- elementos animados ou dentro de área que rola por conta própria;
- `@media (prefers-reduced-transparency: reduce)` e navegador sem `@supports (backdrop-filter: blur(1px))`.

As manchas do fundo ficam em `position: fixed` com `pointer-events: none` e não são animadas. Orçamento: no máximo 3 superfícies com blur visíveis ao mesmo tempo, raio de blur de no máximo 24 px.

## 7. Plano de migração por tela

Cada fase termina com a conferência do inventário (checklist da seção indicada, item por item, no tema claro e no escuro, mobile e desktop) e só segue com o anterior conferido.

| Fase | Escopo | Inventário |
|---|---|---|
| 2.0 | Fundação: `LIGHT_TOKENS`, `virtualColor`, `cssVariablesResolver`, componentes do Mantine, `globals.css`, flag e seletor de tema. Sem tela migrada. | Escuro idêntico (comparação de capturas) |
| 2.1 | Shell desktop e mobile, login e telas públicas, `states.tsx`, `RecoverableError`, PWA | 0, 1, 8 |
| 2.2 | Início (`MobileHome`, Visão geral) e componentes de Dashboard (`MetricValue`, `MinTargetMaxBar`, `InsightCard`, badges) | 0.5 Início, 2.1, 2.16 |
| 2.3 | Treino fora do Modo Treino: registro, planos, detalhe do plano, exercícios, volume, preferências, academias, agente de cardio, insights | 3.1, 3.2, 3.4 a 3.11 |
| 2.4 | Modo Treino, sem blur, com teste em aparelho real | 3.3 inteiro (inclui adendo) |
| 2.5 | Nutrição | 5 inteiro |
| 2.6 | Evolução: sub-telas do Dashboard, corpo, Intervals, gráficos | 2.2 a 2.15, 4 |
| 2.7 | Perfil, conectar e administração; editor de modelos (desktop) | 6, 7 |
| 2.8 | Virada do padrão para claro (decisão do usuário), `brand-guide`, `themeColor`, manifest. **Concluída em 18/12** ([ADR 0080](../adr/0080-tema-claro-padrao.md)) | tudo de novo |

Ordem de migração dentro de cada fase: trocar `BRAND.*` e hex soltos por `var(--mf-*)`, conferir o escuro (sem mudança), depois conferir o claro.

## 8. Correspondência dos mockups com o inventário

| Mockup | Desktop | Mobile |
|---|---|---|
| `inicio.html` | 0.2 shell + 2.1 Visão geral | 0.4 shell + 0.5 Início (`MobileHome`) |
| `treino-do-dia.html` | 3.5 Detalhe do plano (ficha de hoje) | `PlanoDetalheScreen` |
| `modo-treino.html` | 3.3 execução em tela larga | 3.3 execução, registro de série, descanso |
| `nutricao.html` | 5.1 Diário | `NutricaoDiarioScreen` |
| `evolucao.html` | 2.15 Progresso de exercício | 0.5 Hub Evolução + `ExercicioScreen` |
| `editor-modelos.html` | 7.6 Editor de modelo | `DesktopOnlyScreen` ("Disponível no computador") |

Cada mockup termina com a lista de cobertura dos itens da seção correspondente (mostrado, representado ou fora, com motivo).

## 9. Pendências para a fase 2 (não resolvidas aqui)

- Resolvido em 17/12: variante clara `frontend/public/logo-light.svg` com o "FIT" escuro. Ela ainda não é usada; entra no shell na fase 2.1.
- Resolvido em 17/12: as cores seguem o brand guide (`#FF9500 → #E8451C`).
- Resolvido em 18/12 (fase 2.8): `docs/brand/brand-guide.md` agora diz que o claro é o padrão.
- Os cards ilustrados de exercício foram gerados com fundo escuro (`exercise_card_prompt.py`); no claro, ficam dentro de um quadro escuro arredondado até decisão.
- `WorkoutModeShell` usa `backdropFilter: 'blur(10px)'`; o shell mobile usa blur 18 px: manter no escuro, revisar no claro pela regra 6.
