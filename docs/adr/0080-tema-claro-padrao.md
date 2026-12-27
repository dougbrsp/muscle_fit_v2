# ADR 0080: Tema claro como padrão do app (issue #559, fase 2.8)

- **Status**: Aceita, 2026-12-18
- **Data**: 2026-12-18
- **Issue**: #559
- **Relaciona-se a**: [Proposta visual](../design/559-proposta-visual.md) (tokens, seções 5 e 7); [brand guide](../brand/brand-guide.md). Código: `frontend/src/lib/theme/color-scheme-manager.ts` (`themeColorSchemeManager`), `frontend/src/app/layout.tsx`, `frontend/src/app/providers.tsx`, `frontend/src/theme.ts` (`THEME_COLOR`).

## Contexto

O app nasceu escuro (decisão de 2026-09-04 no brand guide). A issue #559 criou um tema claro em fases (2.0 a 2.7), atrás de uma chave de prévia (`light-theme`, `?tema-claro` e `NEXT_PUBLIC_LIGHT_THEME`), porque telas ainda não migradas ficariam escuras dentro do tema claro. Com a paridade das telas conferida (fases 2.1 a 2.7), a chave deixou de ter função.

Em 18/12 o usuário refinou o visual: o fundo saiu do bege ("Porcelana") para cinza neutro (PR #571), ganhou profundidade com manchas azul-ardósia (PR #573) e os vidros ficaram mais transparentes (PR #574).

## Decisão

O tema claro é o padrão do app. O escuro continua como opção do usuário em Perfil > "Tema escuro".

### Mecanismo

- Sem chave de prévia: `light-theme`, `?tema-claro` e `NEXT_PUBLIC_LIGHT_THEME` foram removidas.
- O esquema vem do `localStorageColorSchemeManager` do Mantine (chave `mantine-color-scheme-value`), embrulhado em `themeColorSchemeManager`, que também sincroniza `<meta name="theme-color">` no cliente.
- A preferência salva vence. Sem preferência, o padrão é `light`. `auto` segue o sistema, como no Mantine.
- `theme-color` e o manifest do PWA passam a `#F2F3F5`; `statusBarStyle` passa a `default`.
- O mapa muscular do Modo Treino ganhou cores por esquema (claro `#B45309` secundário e `#7F1D1D` principal; razão de 2,00:1 entre as duas e 3:1 ou mais de cada uma sobre a superfície; `frontend/src/lib/workout-mode-types.ts`), porque as cores do escuro não passam no fundo claro.
  - **Atualização (27/12/2026, PR #685 na `develop`; valores acima substituídos):**
    - #682, pedido do usuário: mapa da ficha e do Modo Treino, principal verde e secundário azul. Claro: `#2F9E44` e `#1D4ED8` (1,95:1 entre as duas). Escuro: `#40C057` e `#2563EB` (2,19:1). Fonte: `muscleMapColors` em `frontend/src/lib/workout-mode-types.ts`.
    - #681, pedido do usuário: mapa de recuperação em verde `#2f9e44` (pronto), amarelo `#facc15` (dose reduzida) e vermelho `#dc2626` (evitar trabalho direto), iguais nos dois temas, pelo campo `mapHex` de `frontend/src/lib/dashboard-status.ts` (`READINESS`). Motivo: a conversão para contraste de texto deixava dois estados quase iguais no mapa. O amarelo fica abaixo de 3:1 sobre branco; o estado também aparece na legenda e na dica.
- Não muda: laranja da marca, tons de status, tema escuro.

### Tokens do claro (valores atuais)

`bg #F2F3F5`; superfícies `#F8F9FA`, `#F5F6F8`, `#E9ECEF`; hairline, overlay e sombras com base `rgba(17,24,39)`; `border-input #828A92`; tinta `#1A1D21`, `#495057`, `#5C636A`; vidro `glass` 0,45, `glassStrong` 0,58, `glassSolid` `#F8F9FA` e `glassEffective` `#EEF0F2`. Fonte única: `LIGHT_TOKENS` em `frontend/src/theme.ts`; os valores do vidro foram ajustados no #576, em 18/12. Detalhe na proposta visual, seção 2.

## Alternativas consideradas

| Decisão | Opção escolhida | Opção recusada | Motivo |
|---|---|---|---|
| Padrão | Claro sem chave | Manter a chave de prévia ligada por build | A chave existia só para proteger telas não migradas; com a paridade conferida, ela só adicionaria um caminho de código e uma variável de ambiente a manter |
| Onde fica a preferência | Aparelho (`localStorage`) | Coluna no perfil do usuário | Exigiria coluna nova e migração; a decisão da fase 2 era revisitar só se o usuário quiser |
| Sem preferência salva | Claro fixo | Seguir o sistema (`auto`) | Decisão do usuário: o claro é a cara do app; `auto` continua aceito se salvo |

## Trade-offs e consequências

- Usuários sem preferência salva passam a ver o claro na promoção para produção. Quem já escolheu o escuro (preferência salva) não muda.
- PWA instalado pode manter a splash e a barra escuras até reler o manifest (o sistema operacional decide quando); `theme-color` dentro do app já sai correto.
- O escuro depende de manter a paridade: toda tela nova precisa usar `var(--mf-*)` e ser conferida nos dois esquemas.
- Os cards ilustrados de exercício, gerados com fundo escuro, seguem em quadro escuro no claro (pendência da proposta visual, seção 9).
- A tabela de contraste da proposta (seção 3) é da fase 1 e não foi recalculada para o cinza neutro.

## Impacto em produção

Prova no artefato real (build `npm run build`, `out/`, da branch `feat/tema-claro-559-padrao`, 18/12):

- **Build**: `out/manifest.json` com `background_color` e `theme_color` em `#F2F3F5`; `out/index.html` com `<meta name="theme-color" content="#F2F3F5">` e `<html data-mantine-color-scheme="light">`; o `ColorSchemeScript` lê `mantine-color-scheme-value`. `grep "light-theme|tema-claro"` em `out/`: nenhuma ocorrência.
- **Chave removida**: `grep NEXT_PUBLIC_LIGHT_THEME|light-theme` em `.github`, `infra`, `scripts`, `docker-compose.yml`, `.env.example` e Dockerfiles: nenhuma ocorrência. Nada a mudar em workflow ou infra.
- **Comportamento**: quem não tem preferência salva passa a ver o claro. Preferência salva (`dark`, `light` ou `auto`) é respeitada.
- **Service worker**: `sw.js` é carimbado com `CACHE_VERSION` (sha) a cada deploy (`deploy-producao.yml`), então há SW novo a cada deploy. `manifest` e `sw.js` saem com `Cache-Control: no-cache`; a navegação é network-first. A atualização é gradual: o manifest antigo fica no precache até o SW novo ativar (`SKIP_WAITING` só sem treino em andamento nem pendências). A splash do PWA instalado só muda quando o sistema relê o manifest.
- **`statusBarStyle` `default`**: só vale para instalação nova no iOS. Quem escolher o escuro no PWA do iOS pode ficar com a barra de status clara.
- **Sem API, banco, motor ou migração**: mudança só de frontend estático (CSS, `theme-color`, manifest).
