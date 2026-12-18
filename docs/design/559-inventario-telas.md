# 559 - Inventário de funcionalidades por tela (fase 1)

Objetivo: conferir a troca de visual contra esta lista. Nenhuma funcionalidade pode sumir.
Fonte: leitura de `frontend/src/app`, `frontend/src/components`, `frontend/src/mobile` e `frontend/src/lib/nav-items.ts` no worktree `feat/visual-claro-559`.
Convenção: um item por funcionalidade, sem estilo. Textos entre aspas são rótulos reais da UI. Nível de detalhe e limites: ver "Não verificado" no fim.

Legenda de estados de cada tela: V = vazio, C = carregando, E = erro, P = sem permissão/RBAC.

---

## 0. Estrutura global

### 0.1 Guarda de sessão e layout autenticado (`(app)/layout.tsx`)
- [ ] Guarda de sessão por `GET /auth/me` antes de renderizar qualquer rota `(app)`.
- [ ] Estado C: loader centralizado enquanto a sessão é confirmada.
- [ ] Estado E (falha transitória 503/rede): "Não foi possível confirmar sua sessão" + botão "Tentar de novo", sem deslogar.
- [ ] 401: redireciona para `/` (login).
- [ ] Error boundary de rota (`error.tsx`) em `(app)` e em `(fullscreen)` ("Algo deu errado nesta tela").
- [ ] Seleção desktop/mobile: flag `useMobileUi` (override por `?mobile=0|1`); flag desligada = shell desktop sempre; ligada = seletor por largura de tela.

### 0.2 Shell desktop (`AppShellLayout.tsx`, `DesktopAppShell`)
- [ ] Cabeçalho com logo (link para `/dashboard`) e texto "MuscleFit".
- [ ] Menu do usuário no cabeçalho: avatar com inicial, nome (oculto em tela pequena), item "Meu perfil" (`/perfil`) e "Sair" (logout + limpa cache do Query + redireciona).
- [ ] Estado C do nome: "Carregando..." enquanto `/auth/me` não responde.
- [ ] Sidebar "Menu principal" com item "Dashboard" expansível (submenu) e itens simples, na ordem de `nav-items.ts`.
- [ ] Submenu Dashboard abre sozinho quando a rota atual começa com `/dashboard`; links do submenu carregam o filtro global (período, exercício, grupo) na query string.
- [ ] Item ativo destacado por prefixo de rota (`isNavItemActive`).
- [ ] Sidebar recolhível (somente desktop): botão "recolher/expandir menu", preferência salva em localStorage, começa expandida; recolhida mostra só ícones com tooltip à direita e `aria-label`.
- [ ] Recolhida: Dashboard vira ícone com menu flutuante "Dashboard" com as sub-rotas.
- [ ] Mobile com flag desligada: sidebar vira drawer aberto pelo botão hambúrguer; clicar num item fecha o drawer.
- [ ] Safe areas (notch) nas bordas do cabeçalho, sidebar e conteúdo.
- [ ] P: itens do menu escondidos por permissão (fail-closed: sem dados de `/auth/me` tudo fica escondido); backend é a barreira real.

### 0.3 Itens do menu e permissão (fonte: `lib/nav-items.ts`)
Submenu Dashboard (permissão `dashboards.ver`):
- [ ] Visão geral `/dashboard`
- [ ] Treinos `/dashboard/treinos`
- [ ] Progressão `/dashboard/progressao`
- [ ] Recuperação `/dashboard/recovery`
- [ ] Grupos musculares `/dashboard/musculos`
- [ ] Corpo `/dashboard/corpo`
- [ ] Cardio `/dashboard/cardio`
- [ ] Nutrição `/dashboard/nutricao`
- [ ] Ciclo de treino `/dashboard/ciclo`
- [ ] Contexto `/dashboard/contexto`
- [ ] Check-in diário `/dashboard/checkin`
- [ ] Motor de geração `/dashboard/engine`
- [ ] Qualidade dos dados `/dashboard/data-quality`
- [ ] Relatórios `/dashboard/relatorios`

Itens simples (rótulo, rota, permissão, só-desktop):
- [ ] Registro de exercícios, `/registro-exercicios`, `treino.registro`
- [ ] Modo Treino, `/modo-treino`, `treino.modo_treino`
- [ ] Agente de Cardio, `/agente-cardio`, `ia.cardio`
- [ ] Insights, `/insights`, `ia.insights`
- [ ] Indicadores Físicos, `/indicadores-fisicos`, `corpo.indicadores`
- [ ] Nutrição, `/nutricao` (ativo por prefixo `/nutricao`), `nutricao.diario`
- [ ] Intervals.icu, `/intervals-icu`, `integracoes.intervals` E Intervals configurado
- [ ] Exercícios, `/exercicios`, `exercicios.catalogo`
- [ ] Volume por grupamento, `/volume-grupamentos`, `volume.grupamentos`
- [ ] Planos de treino, `/planos-treino`, `treino.planos`
- [ ] Academias, `/academias`, `treino.academias`, só-desktop
- [ ] Preferências de Treino, `/preferencias-treino`, `treino.preferencias`
- [ ] Equipamentos x Exercícios, `/equipamentos-exercicios`, `admin.catalogos`, só-desktop
- [ ] Domínio de Exercícios, `/dominio-exercicios`, `admin.catalogos`, só-desktop
- [ ] Regras de carga, `/regras-carga`, `admin.regras_carga`, só-desktop
- [ ] Metas de Ativação, `/metas-ativacao`, `modelos.metas_ativacao`, só-desktop
- [ ] Modelos de treino, `/modelos-treino` (ativo também em `/diagnostico-volume`), `modelos.treino` com ação editar e escopo alunos/todos, só-desktop
- [ ] Usuários, `/usuarios`, `admin.usuarios`
- [ ] Grupos e acessos, `/grupos-acessos`, `admin.grupos`, só-desktop

Redirecionamentos legados (continuam respondendo, sem UI própria; via `LegacyPathRedirect`):
- [ ] `/cardio` para `/dashboard/cardio`
- [ ] `/evolucao-corporal` para `/dashboard/corpo`
- [ ] `/grupos-musculares` para `/dashboard/musculos`
- [ ] `/recuperacao-muscular` para `/dashboard/recovery`
- [ ] `/relatorios` para `/dashboard/relatorios`
- [ ] `/treinos` para `/dashboard/treinos`
- [ ] `/tipos-treinamento` e `/tipos-treinamento/[id]` para `/metas-ativacao` (o `id` é preservado)

### 0.4 Shell mobile (`src/mobile`, flag ligada e layout de celular)
- [ ] Cabeçalho: logo + "MuscleFit" (link para `/dashboard/`) nas telas de 1º nível; avatar com link para `/perfil` (aria "Perfil de <nome>").
- [ ] Cabeçalho em tela de 2º nível: botão "Voltar para <rótulo>" (link ou botão conforme origem; fecha visão aberta antes de sair; sem origem interna abre "Mais"; Nutrição faz replace para `/nutricao/`).
- [ ] Link "Pular para o conteúdo" (acessibilidade).
- [ ] Banner offline (`OfflineBanner`).
- [ ] Barra inferior "Navegação principal" com 5 abas: Início (`/dashboard/`), Treino (`/modo-treino`), Refeição (aria "Adicionar refeição"; toque repetido no destino atual é no-op), Evolução (hub), Mais.
- [ ] Barra inferior some quando o teclado está aberto.
- [ ] Aba ativa marcada (`aria-current`), ícone com traço mais forte.
- [ ] Rolagem preservada ao trocar de aba e restaurada ao voltar; cancelada por gesto do usuário.
- [ ] Folha "Mais" (bottom sheet): grupos Treino, Corpo e nutrição, Conta, Outros (e variantes de título "Corpo e recuperação", "Cardio e nutrição", "Análises" definidas em `primary-nav.ts`), item "Perfil" com o nome do usuário como subtítulo, itens expansíveis (sub-seções abrem sozinhas na rota atual), item destrutivo "Sair".
- [ ] Folha "Mais" fecha ao navegar (inclusive voltar/avançar do navegador).
- [ ] Itens filtrados por permissão e sem as seções só-desktop.
- [ ] Rotas só-desktop no celular: tela "Disponível no computador" (`DesktopOnlyScreen`) com o nome da seção.
- [ ] Error boundary por tela (`ScreenErrorBoundary`) com reset por rota.
- [ ] Tela mobile própria quando existe no registry; senão renderiza a MESMA página desktop (mesma URL e queries).
- [ ] Início mobile (`MobileHome`) e hub Evolução (`EvolucaoHub`).
- [ ] Telas mobile próprias em `mobile/screens/evolucao`: Agente de Cardio, Cardio, Check-in, Ciclo, Contexto, Corpo, Qualidade dos dados, Motor, Exercício, Insights, Intervals, Músculos (+extras), Nutrição, Progressão, Recuperação, Relatórios, Treinos, análise IA em snapshot.
- [ ] Telas mobile próprias em `mobile/screens/telas`: Exercícios, Histórico, Indicadores, Nutrição (Diário, Plano, Check-in, Alimentos, Receitas, Favoritos + navegação), Perfil, Planos, Plano (detalhe), Preferências, Treino (detalhe), Usuários, Volume, gerar plano, editor de exercícios do plano, lista de ativação muscular.
- [ ] Componentes de UI mobile compartilhados: Cards, List, MobileChart, ResponsiveDataList, ScreenHeader, SegmentedFilter, Sheets, StateViews, StickyAction.

### 0.5 Registry de telas mobile (`mobile/screens/registry.ts`, `registry.b.ts`, `registry.c.ts`)
Fonte: leitura dos três registries por inteiro e extração de títulos, mutações, folhas e estados dos arquivos de tela (não linha a linha; ver "Não verificado"). Chave sem barra final; `[x]` = rota dinâmica. Telas B e C carregam sob demanda (`lazyScreen`, `ScreenErrorBoundary` com erro de chunk e recarga); Início e hub são estáticos (PWA offline).
Rotas com tela mobile PRÓPRIA (36, contando Início e hub): `/dashboard`, `/dashboard/?hub=evolucao`, `/dashboard/treinos`, `/dashboard/progressao`, `/dashboard/recovery`, `/dashboard/musculos`, `/dashboard/corpo`, `/dashboard/cardio`, `/dashboard/nutricao`, `/dashboard/ciclo`, `/dashboard/checkin`, `/dashboard/contexto`, `/dashboard/engine`, `/dashboard/data-quality`, `/dashboard/insights`, `/insights`, `/dashboard/relatorios`, `/dashboard/exercicios/[exerciseId]`, `/agente-cardio`, `/intervals-icu`, `/registro-exercicios`, `/registro-exercicios/[activityId]`, `/planos-treino`, `/planos-treino/[id]`, `/exercicios`, `/usuarios`, `/nutricao`, `/nutricao/favoritos`, `/nutricao/plano`, `/nutricao/checkin`, `/nutricao/alimentos`, `/nutricao/receitas`, `/indicadores-fisicos`, `/perfil`, `/preferencias-treino`, `/volume-grupamentos`.
Rotas SEM tela mobile própria (renderizam a página desktop na mesma URL): `/modo-treino`, `/conectar`, `/redefinir-senha`, `/esqueci-senha`, login `/`, `/academias` (só-desktop), `/diagnostico-volume/[templateId]` e demais só-desktop de administração.
- [ ] Início (`MobileHome`): título "Início"; grupos "Treino de hoje" (nome do slot ou Modelo, resposta do backend, "Ciclo: x/y"), "Recuperação" (selo de severidade; selo de qualidade só para admin; manchete; "Grupos prontos: x de y"; linha "Ver prontidão e sinais"), "Próxima ação" (1 `InsightCard` compacto ou estado "tudo certo"; linha "Ver todas as N sugestões"/"Ver lista completa de sugestões"); `NutritionTodayCard` com `CheckinCard`; botão "Ver visão geral completa"/"Ocultar visão geral completa" (expande o `DashboardOverviewClient`, montado só aberto); botão fixo "Iniciar treino" (link para `/modo-treino`, aria "Iniciar treino: <slot>"). Atalhos só-desktop e hrefs inseguros são descartados (`safeInternalHref`). C: skeleton "Carregando o início". E: "Não foi possível carregar o início" + "Tentar de novo".
- [ ] Hub Evolução (`EvolucaoHub`): título "Evolução", subtítulo "Seus resultados, por objetivo"; grupos de links (`evolucaoGroupsFor`, itens por papel; Intervals.icu só se configurado); links do Dashboard carregam o filtro global. Só navegação.
- [ ] Agente de Cardio (`AgenteCardioScreen`): filtro de folha "Janela de contexto"; folha "contexto do agente" (carga Intervals com gráfico "Aptidão, fadiga e forma por dia", link "Abrir Intervals.icu", sono "Sono por dia", esforço EPOC/PAI, "Recuperação muscular (14 dias)"); gerar recomendação (assíncrona; "Erro ao iniciar a geração", "A geração falhou"); histórico paginado por "carregar mais"; excluir recomendação em folha "Confirmar exclusão" (Cancelar/Excluir vermelho; desabilitado offline); E com tentar de novo.
- [ ] Cardio (`CardioScreen`): "Cardio sincronizado do Intervals.icu e FC de cada sessão."; linhas "Contínuo × intensa" (minutos por tipo por semana), "Todas as semanas", "Por modalidade", "Atividades de cardio" (abrem folhas); V: "Nenhuma sessão de treino neste período".
- [ ] Check-in diário (`CheckinScreen`): "Disposição, dor muscular, estresse, humor e libido, de 1 a 5."; registrar check-in (mutação), "Últimos dias", folha "Apagar check-in?" (Cancelar/Apagar), link "Abrir Recuperação"; V: "Nenhum check-in registrado ainda".
- [ ] Ciclo (`CicloScreen`): "Posição no ciclo do Modelo atribuído e cobertura de volume por grupo."
- [ ] Contexto (`ContextoScreen`): "Resumo do período", linha do tempo, link "Abrir Insights"; botão "Registrar evento de contexto" abre folha com Tipo, Data, Data final (opcional), Intensidade (opcional, faixa fixa), Nota (opcional, 255 caracteres) e botão "Registrar" (desabilitado offline ou sem a tabela: aviso de migração pendente; validação por campo; notificação verde ao salvar; aviso de que o mesmo tipo duas vezes no dia cria dois eventos); V: "Nada anotado neste período".
- [ ] Corpo (`CorpoScreen`): "Peso, medidas, bioimpedância estimada e sinal de recomposição."
- [ ] Qualidade dos dados (`DataQualityScreen`): V: "Tudo certo".
- [ ] Motor de geração (`EngineScreen`): V: "Esta ficha não tem itens".
- [ ] Exercício (`ExercicioScreen`): título = nome do exercício, "Estou evoluindo neste exercício, em condições comparáveis?"; folha de confirmação de reinício (Cancelar / botão vermelho de confirmação, loading); mesma regra de permissão e textos da 2.15.
- [ ] Sugestões (`InsightsDashboardScreen`): "Sugestões", aviso de que nenhuma sugestão muda ficha, meta ou prescrição; paginação anterior/próxima (`PAGE_SIZE`); V: "Nenhuma sugestão".
- [ ] Insights IA (`InsightsIaScreen`): "Insights", pergunta livre + janela, geração por mutação, cartão "Resultado" (mesmo contrato da 3.7).
- [ ] Intervals (`IntervalsScreen`): E/não configurado: "Integração não configurada" + "Ir para o perfil"; seletor "Janela" (folha); "Resumo do período", "Minutos por dia", "Carga (training load) por dia", "Fitness, fadiga e forma", "Ramp rate", "Atividades por dia", "Atividades recentes" (até 30; limites expansíveis por botão); tocar num ponto abre folha "Wellness de <data>" (Fitness CTL, Fadiga ATL, Forma TSB, Ramp rate; campos FC de repouso e HRV editáveis, marca "editado manualmente", PATCH só do que mudou, "Informe um número.", "Não foi possível salvar."); ações de limpar a edição manual (2 botões, desabilitados offline).
- [ ] Músculos (`MusculosScreen` + `MusculosExtras`): V: "Nenhuma série neste período" e "Sem dados"; "Gráfico por período".
- [ ] Nutrição painel (`NutricaoScreen`): "Nutrição: painel", "Como a alimentação está indo em relação ao plano e ao corpo."; E com tentar de novo.
- [ ] Progressão (`ProgressaoScreen`): "Por grupo muscular e, abaixo, por exercício com veredito de tendência."; E de tendência com botão de recarregar; cada exercício leva a `/dashboard/exercicios/[id]`.
- [ ] Recuperação (`RecoveryScreen`): "Prontidão por grupo e os sinais que concordam ou divergem dela."; V: "Sem sinais", "Sem recorte".
- [ ] Relatórios (`RelatoriosScreen`): linha "O que vem no relatório" (folha com seções e detalhamento diário); gerar relatório; E com tentar de novo.
- [ ] Treinos (`TreinosScreen`): "O que estava planejado, o que foi executado e o que ficou pelo caminho."; "Sessões" (paginadas por botão; V: "Nenhum treino no período"), folha da sessão ("Prescrito × executado"; V: "Sem exercícios"), "Consistência", "Aderência parcial", "Resumo da semana", "Evolução por semana ISO", "Distribuição de RPE", "Análise com personal trainer IA" (mutação) e folha "Dados usados pela IA" (`AnaliseIaSnapshotMobile`).
- [ ] Histórico (`HistoricoScreen`, `/registro-exercicios`): busca (aria "Buscar treino"), lista "Treinos lançados", "mostrar mais" (`PAGE_SIZE`), botão "Novo treino" fixo, 2 mutações (criar e excluir).
- [ ] Detalhe do treino (`TreinoDetalheScreen`): cabeçalho "Treino", V: "Nenhum exercício lançado neste treino ainda."; 6 mutações (editar treino, kcal, lançar/editar/excluir série e exercício); botão de adicionar exercício e "Voltar" para `/registro-exercicios` se não achar o treino.
- [ ] Planos (`PlanosScreen`): "Planos de treino", "Fichas geradas dos seus Modelos"; botão "Gerar novo plano" (`GerarPlanoView`); excluir ficha (confirmação; "Não foi possível excluir o plano.").
- [ ] Plano (`PlanoDetalheScreen`): cabeçalho "Plano" editável ("Não foi possível salvar as alterações."), `PlanExercisesEditor` (reordenar, trocar equipamento, remover, adicionar), `PlanActivationPreviewList`, atualizar prescrição ("Não foi possível atualizar a prescrição."), recomendação de cardio (gerar/excluir; "Não foi possível gerar a recomendação de cardio.", "Não foi possível excluir a recomendação."), excluir plano ("Não foi possível excluir o plano."); 5 mutações.
- [ ] Exercícios (`ExerciciosScreen`): busca e lista com progressão (aria "Progressão do exercício").
- [ ] Usuários (`UsuariosScreen`, só admin; "Acesso restrito a administradores."): lista (aria "Usuários"), "Novo usuário" (formulário, Cancelar/Criar), detalhe/edição (papel, status, foto: enviar e remover; "Resetar senha" com senha temporária exibida uma vez; "Desativar" com confirmação; erros "Não foi possível criar/salvar/desativar/resetar/atualizar a foto").
- [ ] Nutrição Diário (`NutricaoDiarioScreen`): "Diário", "Refeições do dia; meta e totais vêm do motor de nutrição"; botão fixo de nova refeição; E com "Tentar de novo"; 1 mutação.
- [ ] Nutrição Plano, Check-in, Alimentos, Receitas: envolvem o mesmo `PlanoClient`, `CheckinClient`, `AlimentosClient`, `ReceitasClient` do desktop dentro de `MobileNutritionPresentation` (mesmas ações e estados das seções 5.2 a 5.5); Preferidos (`NutricaoFavoritosScreen`): "Preferidos", "Os alimentos que você mais usa, com a porção padrão", `FavoritesManager` sem bordas. Navegação entre seções em `NutricaoNav` (`nutricao-secoes.ts`).
- [ ] Indicadores físicos (`IndicadoresScreen`): seletor de seção (uma por vez): "Bioimpedância", "Medidas por fita", "Recuperação (Intervals.icu)", "Sono", "Esforço (EPOC / PAI)"; mesmas seções, formulários e mutações do desktop; tabelas viram lista; seções visitadas ficam montadas.
- [ ] Perfil, Preferências e Volume (`PerfilScreen`, `PreferenciasScreen`, `VolumeScreen`): envolvem `PerfilClient` (inclui `?troque-senha=1`), `PreferenciasTreinoClient` e `VolumeGrupamentosClient` em `MobileRecordsPresentation`; comparativos de volume viram lista (último período em destaque, todos por toque).
- [ ] `DesktopOnlyScreen`, `ScreenErrorBoundary` (E: tela de erro com recarregar; erro de chunk), `BackToCloseHere` (voltar fecha a visão aberta), `view-stack` (pilha de visões dentro de uma tela).
- [ ] Padrões repetidos nas telas mobile: folhas (`BottomSheet`) para filtros e detalhes; botões de ação desabilitados offline (`useOnlineStatus`); mutações com `networkMode: 'always'` (offline falha na hora, nunca dispara sozinha); alvos de toque de 44 a 48 px.

---

## 1. Telas públicas

### 1.1 Login (`/`, `LoginClient.tsx`)
- [ ] Campos "Usuário" (placeholder `seu.usuario`) e "Senha".
- [ ] Botão de entrar (Turnstile não aparece no login; só em esqueci-senha); notificação "Login realizado com sucesso"; redireciona.
- [ ] Estado E: alerta "Não foi possível entrar".
- [ ] Link "esqueci minha senha" para `/esqueci-senha`.
- [ ] Logo clicável (aria "MuscleFit - ir para a pagina inicial").

### 1.2 Esqueci a senha (`/esqueci-senha`)
- [ ] Campo "Usuário ou e-mail" e envio.
- [ ] Turnstile; E: "Verificação de segurança indisponível".
- [ ] Sucesso: "Solicitação recebida" (resposta neutra).
- [ ] E: "Não foi possível enviar".
- [ ] Link de volta ao login (`/`).

### 1.3 Redefinir senha (`/redefinir-senha`)
- [ ] Campos "Nova senha" (mínimo 8 caracteres) e "Confirme a nova senha".
- [ ] Estado "Link inválido" com link para `/esqueci-senha`.
- [ ] Sucesso "Senha redefinida" com link para login.
- [ ] E: "Não foi possível redefinir".

---

## 2. Dashboard (`/dashboard/*`)

Elementos comuns do Dashboard (componentes em `components/dashboard`): seletor de período global (`DashboardPeriodSelect`) e filtros na query string, `DashboardNavLinks`, `MetricValue`, `MinTargetMaxBar`, `PlannedVsRealizedBar`, `InsightCard`, `OverviewBlockCard`, badges de status/severidade/tendência/prontidão, `AiMarkdown`, estados padrão (`states.tsx`: carregando, vazio, erro com "tentar de novo").
- [ ] Seletor de período presente nas sub-telas que dependem de período; rota inválida de período mostra "Período inválido" (Grupos musculares).
- [ ] Erro padrão em todas as sub-telas: "Não foi possível carregar ..." com ação de repetir.

### 2.1 Visão geral (`/dashboard`)
- [ ] Bloco "Aderência no período": "Sessões com ficha / esperadas" e "Sessões avulsas".
- [ ] Bloco de prontidão: "Grupos prontos / dose reduzida / sem trabalho direto".
- [ ] Bloco de sinais: "Sinais que concordam / divergem / sem baseline".
- [ ] Bloco de peso: "Peso (média 7 dias)", "Variação da média no período", "Pesagens por semana".
- [ ] Bloco "Qualidade dos dados" (resumo e link para a sub-tela).
- [ ] Cartões de bloco (`OverviewBlockCard`) com links para as sub-telas.
- [ ] E: "Não foi possível carregar a visão geral."

### 2.2 Treinos (`/dashboard/treinos`)
- [ ] Lista de sessões do período; V: "Nenhum treino registrado no período selecionado."
- [ ] Detalhe de uma sessão: "Prescrito × executado", V: "Nenhum exercício registrado nesta sessão."
- [ ] Indicador de recorde (tooltip: melhor carga no mesmo equipamento e convenção de carga).
- [ ] "Aderência parcial" e V: "Sem itens classificados".
- [ ] Séries efetivas, status, recordes (valores vindos do backend).
- [ ] E: "Não foi possível carregar as sessões." / "...a sessão." / "...a consistência."

### 2.3 Progressão (`/dashboard/progressao`)
- [ ] Filtros "Grupo muscular" (placeholder "Todos") e "Exercício" (busca; "Nenhum exercício encontrado").
- [ ] Gráfico e tabela de progressão do exercício (e1RM/carga de topo); "Sem carga de topo" para sessão de prática de forma.
- [ ] Painel de progressão por grupo muscular e painel de exercícios estagnados (stall).
- [ ] V: "Nenhuma sessão registrada para este exercício no período selecionado."
- [ ] E: "Não foi possível carregar a progressão deste exercício."

### 2.4 Recuperação (`/dashboard/recovery`)
- [ ] Sinais de recuperação (V: "Nenhum sinal disponível no período.").
- [ ] Prontidão por grupo muscular (V: "Nenhum grupo muscular treinado no período selecionado.").
- [ ] Métricas com recorte por dia de treino (V: "Nenhuma métrica com recorte por dia de treino nesta janela.").
- [ ] Nota de que nenhum sinal isolado caracteriza o estado.
- [ ] E: "Não foi possível carregar a recuperação."

### 2.5 Grupos musculares (`/dashboard/musculos`)
- [ ] Controles "Ordenar por" e "Mostrar prontidão".
- [ ] Lista/tabela de grupos com mínimo/alvo/máximo (`MinTargetMaxBar`), tendência por grupo e mapa corporal.
- [ ] Ativação muscular 7 dias (`MuscleActivation7d`) e tendência por grupo (`MuscleGroupTrend`).
- [ ] Legenda: "Direto (alvo principal) · indireto (auxiliar) · estabilizador".
- [ ] Aviso "Sem meta cadastrada para: ..." com grupos genéricos.
- [ ] Detalhe por grupo em painel com "Fechar detalhe"; V: "Nenhuma série deste grupo no período".
- [ ] V: "Nenhum grupo com meta nem volume no período".
- [ ] "Período inválido".

### 2.6 Corpo (`/dashboard/corpo`)
- [ ] "Sinal de recomposição" e "Limitações".
- [ ] "Peso": última pesagem, média de 7 dias, variação da média, pesagens por semana; V: "Nenhuma pesagem no período. Dias sem pesagem não viram zero."
- [ ] "Desempenho (e1RM médio dos comparáveis)"; V: "Nenhum exercício com histórico comparável no período."
- [ ] Medidas de cintura (protocolo / fora); V: "Nenhuma medida de cintura no período".
- [ ] "Outras medidas" com "Variação no período"; V: "Nenhuma outra medida no período."
- [ ] "Bioimpedância": gordura corporal, massa muscular, água corporal, variações.
- [ ] "Marcos e mudanças de fase"; V: "Nenhum marco no período."
- [ ] Link para `/indicadores-fisicos`.
- [ ] E: "Não foi possível carregar o corpo."

### 2.7 Cardio (`/dashboard/cardio`)
- [ ] "Resumo do período": sessões de cardio, minutos, distância, calorias, carga (Intervals), FC média, FC máxima; tooltips de fonte (cache do sincronismo; atividades fora dos totais).
- [ ] "Próxima sessão recomendada" (link para `/agente-cardio`).
- [ ] "Cardio por semana", "Planejado × realizado", "Por modalidade".
- [ ] "Carga e recuperação": Aptidão (CTL), Fadiga (ATL), Forma (TSB), HRV, FC de repouso.
- [ ] "PAI 7 dias (estimado)".
- [ ] "Zonas de FC em uso" (V: sem zonas, link para `/perfil`); minutos por zona.
- [ ] "FC por sessão de treino" com FC média e máxima e avisos de casamento com Intervals.icu.
- [ ] "Atividades de cardio" (lista); V: "Nenhuma sessão de treino neste período" / "Nada de cardio e nenhuma FC de sessão neste período".
- [ ] Link para `/intervals-icu`.
- [ ] E: "Não foi possível carregar o cardio."

### 2.8 Nutrição (`/dashboard/nutricao`)
- [ ] Seletor "Período".
- [ ] "Aderência": dias registrados, sem registro, energia na tolerância, proteína no mínimo, dias incompletos; barras por semana + tabela equivalente.
- [ ] "Energia e macros × meta"; V: "Sem dia fechado com meta e refeição de total completo no período".
- [ ] "Peso, % de gordura e massa muscular" (linhas com média móvel e alvo do plano); V: "Sem pesagem no período".
- [ ] "Sobre o ritmo do peso".
- [ ] "Projeção até o alvo": atual, alvo, prazo estimado, do caminho; V: "Sem alvo no plano" / "Sem plano publicado"; "Sobre a projeção".
- [ ] "Caminho até o alvo: plano × ritmo real" (curvas); V: "Sem curvas de projeção".
- [ ] "Gasto observado (TDEE adaptativo)": pela fórmula, observado, sugestão; "Por que ainda não há sugestão".
- [ ] "O que falta para o painel ficar completo".
- [ ] Link para `/nutricao`.
- [ ] E: "Não foi possível identificar o usuário" e "Não foi possível carregar o painel de nutrição" (botão tentar de novo).

### 2.9 Ciclo de treino (`/dashboard/ciclo`)
- [ ] Cobertura do ciclo por grupo muscular (meta, realizado, projetado); V: "Nenhum grupo muscular no ciclo".
- [ ] Aviso "Nenhuma Meta de Ativação resolvida para este modelo".
- [ ] Link para `/planos-treino`.
- [ ] E: "Não foi possível carregar o ciclo de treino."

### 2.10 Contexto (`/dashboard/contexto`)
- [ ] "Resumo do período" e "Linha do tempo" de eventos.
- [ ] Eventos derivados (troca de ficha/academia): somente leitura, marcados "Evento derivado".
- [ ] Eventos manuais: apagar ("Apagar evento").
- [ ] Formulário "Registrar evento de contexto": Tipo, Data, Data final (opcional), Intensidade (opcional), Nota (opcional).
- [ ] V: "Nada anotado neste período".
- [ ] Link para `/dashboard/insights`.
- [ ] E: "Não foi possível carregar o contexto."

### 2.11 Check-in diário (`/dashboard/checkin`)
- [ ] Formulário com "Dia", escores opcionais (nenhum obrigatório; "Deixar em branco (não respondido)") e "Nota (opcional)".
- [ ] Histórico de check-ins; V: "Nenhum check-in registrado ainda".
- [ ] Link para `/dashboard/recovery`.
- [ ] E: "Não foi possível carregar os check-ins."

### 2.12 Motor de geração (`/dashboard/engine`)
- [ ] "Histórico de gerações" por período; seletor de "Ficha gerada".
- [ ] Auditoria da ficha selecionada (itens).
- [ ] V: "Nenhuma ficha gerada no período" / "Nenhuma ficha encontrada" / "Nenhuma geração neste período." / "Esta ficha não tem itens."
- [ ] E: "Não foi possível carregar as gerações do período." e "...a auditoria desta ficha."

### 2.13 Qualidade dos dados (`/dashboard/data-quality`)
- [ ] "Confiança nas conclusões".
- [ ] Lista de problemas com severidade; aviso "Item de cadastro: não depende do período".
- [ ] V: "Nenhum problema de qualidade encontrado no período."
- [ ] E: "Não foi possível carregar a qualidade dos dados."

### 2.14 Relatórios (`/dashboard/relatorios`)
- [ ] Seletor "Período" + "Data inicial" e "Data final".
- [ ] Geração do relatório em Markdown (renderizado com `SafeMarkdown`/`LazyMarkdown`).
- [ ] E: "Não foi possível gerar o relatório."

### 2.15 Progresso de exercício (`/dashboard/exercicios/[exerciseId]`)
Fonte lida por inteiro: `ExerciseProgressClient.tsx`. Mobile: `ExercicioScreen` (registry B).
- [ ] Link "Voltar para Progressão" (preserva filtros do Dashboard), seletor "Objetivo da progressão" (segmentado; só aparece com `/training-goals` carregado; `null` = default do backend) e `DashboardPeriodSelect` (período; `rangeError`).
- [ ] Cabeçalho: nome do exercício, selo do equipamento da última exposição ("Equipamento não identificado" se faltar), selo da convenção de carga com tooltip (laranja e sufixo " (assumida)" quando `default_total`), linha "reinício" (`resetAtText`) se houve reinício.
- [ ] "Leitura atual": `StatusBadge` de progressão, `ScopeCaption`, "Condição: <fadiga>", lista "Por que este status:", bloco de tendência por janela (título com tooltip, selo, "Variação ... (e1RM médio ...)", razões), rodapé "Período de ... a ... · N exposição(ões) · regra <versão>".
- [ ] `PartialState` (qualidade dos dados e limitações).
- [ ] Ação destrutiva "Reiniciar progressão" (botão discreto cinza com ícone, visível só com permissão `progressao`/`editar`): abre modal "Reiniciar progressão deste exercício?" com texto de confirmação, botões "Cancelar" e "Reiniciar" (vermelho, com loading); erro dentro do modal ("Não foi possível reiniciar", role alert, o backend devolve 409 se há treino em andamento); sucesso fecha o modal e mostra alerta verde "Progressão reiniciada." (dispensável). Constantes em `lib/progression-reset.ts`.
- [ ] V pós-reinício: "Sem referência desde o reinício" / "A primeira execução válida vira a nova base."
- [ ] V: "Ainda não dá para dizer se você está evoluindo" (INSUFFICIENT_DATA sem reinício; exige duas exposições comparáveis).
- [ ] Cartão "Última exposição vs. a anterior": tabela Métrica/Anterior/Atual/Variação (cor por desfecho do motor), aviso laranja quando o par não é comparável, rolagem horizontal interna.
- [ ] Cartão "Tendência — <métrica>" (gráfico, legenda "1RM estimado (Epley + RIR): estimativa, não medida."; V: "Ainda não há duas exposições comparáveis com valor para desenhar uma linha." ou texto de série indisponível; contagem de excluídas).
- [ ] Cartão "1RM estimado — todos os objetivos" (`UnifiedE1rmChart`, pontos de força destacados, deload tracejado; some sem pontos de força nem deload).
- [ ] Cartão "RPE médio por sessão" (só séries de trabalho; "Média do período"; V: "Ainda não há duas sessões comparáveis com RPE registrado para desenhar uma linha."; contagem sem RPE e excluídas).
- [ ] Cartão "Recordes comparáveis": "Melhor 1RM estimado" (com nota "não confiável (>N reps)") e "Melhor carga", com data; V: "Nenhuma exposição comparável com este valor no período."
- [ ] Cartão "Histórico de exposições": tabela desktop (Data, Equipamento+convenção, Posição+fadiga, Séries efetivas, Melhor carga, RPE médio, 1RM est., Tonelagem) e cartões no mobile (`md`); selo laranja "Não comparável · <motivo>" com tooltip; linhas não comparáveis esmaecidas; mais recente primeiro; V: "Nenhuma exposição no período".
- [ ] Cartão "Decisões do motor de progressão" (selo "Evidência secundária"; data, decisão, "fase A → B", versão do motor); some se vazio.
- [ ] E: "Exercício não encontrado" (404 ou id inválido; sem retentativa no 404) e "Não foi possível carregar o progresso deste exercício."; C: skeletons.

### 2.16 Sugestões / Insights do Dashboard (`/dashboard/insights`)
- [ ] Lista de sugestões com paginação "anterior/próxima" (desabilitadas conforme `offset`/`has_more`).
- [ ] Aviso de que nenhuma sugestão altera ficha, meta ou plano sozinha.
- [ ] `InsightCard`s com severidade.
- [ ] E: "Não foi possível carregar as sugestões."

---

## 3. Treino

### 3.1 Registro de exercícios, lista (`/registro-exercicios`)
- [ ] Botão de novo treino (abre `NewWorkoutModal`).
- [ ] Filtros: "Buscar treino" (texto), "Período", "Academia" (Todas), "Condutor" (Todos).
- [ ] Lista de treinos com ação "Abrir treino" e "Excluir treino" (confirmação "Confirmar exclusão").
- [ ] Paginação (`TablePager`).
- [ ] V: "Nenhum treino encontrado com os filtros atuais"; E: "Erro ao carregar treinos".
- [ ] Mobile: tela própria Histórico (`HistoricoScreen`) + detalhe `TreinoDetalheScreen`.

### 3.2 Detalhe do treino (`/registro-exercicios/[activityId]`)
- [ ] Cabeçalho com dados do treino e edição de "kcal gastas" (editar/salvar/cancelar).
- [ ] Botão de editar treino (modal "Editar treino"): objetivo do treino, dor muscular (0-10), dor articular.
- [ ] Lista de exercícios lançados; V: "Nenhum exercício lançado neste treino ainda."
- [ ] Formulário de lançar exercício: Grupo muscular, Equipamento, Exercício canônico, "Associar a exercício da ficha" (placeholder "Nenhum (exercício avulso)"), botão pré-preencher a partir da ficha.
- [ ] Campos da série: Tipo, Medida, Reps E/D, Tempo (s), Carga (kg), RPE (E/D), Dor muscular, Dor articular.
- [ ] Editar/excluir série e exercício (confirmação); modal "Mudar o equipamento do exercício?".
- [ ] V das listas dependentes: "Nenhum grupo muscular encontrado", "Nenhum equipamento cadastrado para esse grupo", "Nenhum exercício encontrado para este equipamento", "Nenhum exercício encontrado na ficha".
- [ ] Ativação muscular calculada (`MuscleActivationTable`, `MuscleBodyMap`); V: "Nenhuma ativação muscular calculada para este treino".

### 3.3 Modo Treino (`/modo-treino`, layout fullscreen `(fullscreen)`)
Layout fullscreen: sem sidebar.
- [ ] Guarda de sessão própria (E: "Não foi possível confirmar sua sessão"); error boundary "Algo deu errado nesta tela".
- [ ] Tela de seleção de modo (`ModeSelectScreen`): iniciar por ficha planejada, por modelo atribuído (gera rascunho; botão confirmar rascunho) ou treino livre (freeform); voltar.
- [ ] V: "Nenhuma ficha planejada encontrada.", "Nenhum rascunho gerado.", "Nenhum modelo de treino atribuído".
- [ ] Execução do plano (`PlanExecutionScreen`): exercício atual, lista "Exercícios restantes", prévia do próximo exercício, progresso geral do treino, painel "Músculos", "Adicionar exercício avulso", pular exercício ("Fazer qual exercício agora?"), estender treino.
- [ ] Briefing do exercício (`ExerciseBriefingScreen`): "Ajuste de hoje", "Como estamos", "Treino anterior", "Como executar" (card ampliável), editar fabricante do aparelho nesta academia.
- [ ] Registro de série (`SetLoggerCard`): reps, carga, RPE, lado esquerdo/direito, "Dica da IA", "Treino anterior", "Info: como executar", "Mais opções", "Músculos", plano por série (pular aquecimento).
- [ ] Recomendação do motor após salvar série (`RestRecommendation`): editar série executada, avaliação da IA.
- [ ] Temporizadores: descanso (`RestTimer`, -15 s/+15 s) e execução (`ExecutionTimer`: iniciar, pausar, retomar, reiniciar).
- [ ] Trocar equipamento (`EquipmentSubstituteModal`): busca; V: "Nenhuma alternativa além do equipamento atual", "Nenhum equipamento encontrado", "Nenhum outro equipamento cadastrado para este grupo".
- [ ] Modo Intensivo/técnicas (`IntensiveBlock`, `IntensiveSetEntry` com rep extra +/-, `IntensiveReview`; V: "Nenhuma série registrada neste bloco.").
- [ ] Painéis de deload (`DeloadPanels`).
- [ ] Freeform (`FreeformScreen`): escolher grupo, equipamento, exercício, medida da série; avisos "Nenhuma academia selecionada nesta sessão", "Nenhum equipamento cadastrado para este grupo", "Nenhum exercício cadastrado para este equipamento".
- [ ] Encerrar exercício (`FinishExerciseModal`), encerrar treino (`FinishWorkoutConfirmModal`), finalizar com reps pendentes (`PendingRepsFinishModal`), "Sair do modo de treino" (confirmação), "Treino concluído".
- [ ] Indicador de sincronização (`SyncIndicator`): fila offline, "sincronizar agora", resolver conflito (duas opções).
- [ ] E: "Não foi possível abrir o treino".

Adendo (rótulos que vêm de expressão JSX ou de constantes, e teclado). Fonte: extração de strings e leitura dirigida de `ModeSelectScreen`, `SetLoggerCard`, `PlanExecutionScreen`, `RestRecommendation`, `WorkoutModeClient`, `WorkoutModeShell`, `DragNumberField` e outros (ver "Não verificado": `PlanExecutionScreen` tem mais de 2.300 linhas e `SetLoggerCard` mais de 1.400, não lidos por inteiro).
- [ ] Teclado: o Modo Treino NÃO tem atalhos globais (nenhum `keydown` de janela encontrado). Teclado só em `DragNumberField` (ArrowUp/ArrowDown ajustam por passo, Home/End vão ao mínimo/máximo, botões "Diminuir/Aumentar <campo>") e em `ExerciseBriefingScreen` (editar fabricante: Enter salva, Escape cancela). Os campos numéricos de reps, carga e RPE precisam seguir operáveis por toque e por teclado.
- [ ] Cabeçalho (`WorkoutModeShell`): título "Modo de treino", interruptor "IA por série", botão "Sair do modo de treino" (modal "Sair do modo de treino": Cancelar / Sair); aviso do modo avançado (`WorkoutModeNotice`), `WakeLockNotice` (tela ligada) e `StorageStatusNotice` (armazenamento do aparelho).
- [ ] Seleção de modo (`ModeSelectScreen`): "Modo de treino"; alerta "Treino em andamento encontrado" com "Retomar"; três cartões: "Gerar ficha do meu modelo", "Ficha existente", "Treino avulso" ("Sem ficha — escolha equipamento e exercício na hora, um de cada vez."). Gerar: campos "Modelo de treino", "Slot do modelo" (opção "Automático (próximo do ciclo)"), "Academia", "Data", "Objetivo (opcional)", "Descanso mínimo (s)", "Descanso máximo (s)" (nota: exercícios com descanso no Modelo usam o do Modelo), botão "Gerar ficha" ("Pode levar até 1 minuto."), "Confirmar e começar treino", "Voltar"; V: "Nenhum modelo de treino atribuído". Existente: V "Nenhuma ficha planejada encontrada."; E "Não foi possível carregar as fichas planejadas.". Avulso: "Academia", "Conduzido por", "Começar treino avulso".
- [ ] Execução (`PlanExecutionScreen`): selos "Concluída"/"Pulada" por exercício; menu de ações do exercício com "Trocar exercício", "Pular exercício", "Encerrar técnica"; botões "Registrar série", "Pular este exercício", "Escolher equipamento" (aviso "Escolha o equipamento antes de iniciar este exercício."), "Exercício avulso", "Adicionar exercício avulso" (ícone com aria e modal), "Encerrar treino", "Tentar novamente"; "Ficha concluída!" ao terminar; aquecimento "Aquecimento 1"/"Aquecimento 2" com "Concluí"/"Pular" e "Pular aquecimento"; notificações (`notifications.show`) em dois pontos; lista restante com "Ver todos (N)"/"Ver menos" e "série/séries".
- [ ] Pular exercício (`SkipExerciseModal`): "Fazer qual exercício agora?"; V: "Não há outro exercício pendente nesta ficha."
- [ ] Encerrar exercício (`FinishExerciseModal`): "Encerrar exercício" com opção "Ir para o próximo da lista". Encerrar treino (`FinishWorkoutConfirmModal`): "Encerrar treino", "O treino será finalizado. As séries e os exercícios já registrados ficam salvos.", "Confirmar encerramento".
- [ ] Reps pendentes (`PendingRepsFinishModal`): título "N série(s)" ou "Repetições confirmadas"; por série campo de repetições e botão "Confirmar"/"Salvando…"; rodapé "Finalizar treino" (tudo confirmado) ou "Finalizar mesmo assim", "Finalizando…".
- [ ] Registro de série (`SetLoggerCard`): campos "Repetições"/"Reps", "Carga", "Segundos" (por medida), "Lado esquerdo"/"Lado direito" (reps e carga por lado); "Mais opções" (gaveta: "Dor muscular (0-10)", "Dor articular nesta série", "Anotações da série"); "Músculos"; "Como executar" (+ "Ampliar o card de como executar", "Info: como executar"); "Dica da IA" e "Treino anterior" (ícones com aria); menu de ações: "Trocar equipamento/exercício", "Pular exercício", "Encerrar exercício", "Encerrar treino", "Pular série", "Pular aplicação"; aviso "Preencha os campos da série para finalizar."; "A carga da próxima série segue a regra do motor."; estados da IA: "Avaliando série com IA...", "Avaliação de IA indisponível para esta série.", "Resumindo exercício com IA...", "Resumo de IA indisponível para este exercício.", "Resumo do exercício"; cor da prévia (laranja se limitada pelo teto, verde se não); progressão subiu/desceu (verde/vermelho); "ver mais/ver menos".
- [ ] Pós-série (`RestRecommendation`): região "Série salva e recomendação do motor", "Série salva", "Avaliação da IA", "Editar" (editar série executada: "Reps", "Carga", Salvar/Cancelar), "ver mais/ver menos".
- [ ] Ajuste rápido de carga (`QuickLoadAdjustment`): opções com aria próprio, campo "Carga planejada (<unidade>)", "Editar", "Desfazer", "Cancelar".
- [ ] Temporizadores: `RestTimer` (rótulo de fase ou "Descanso", botões "Menos <passo> s" e "Mais <passo> s", relógio com aria); `ExecutionTimer` ("Tempo restante" com alvo, "Cronômetro" sem; "Iniciar", "Pausar", "Retomar", "Refazer", "Encerrar antes"/"Encerrar").
- [ ] Deload (`DeloadPanels`): "Sessão de deload (semana de deload ativa)" / "Sessão de deload"; "Marcar como sessão de deload (até a 1ª série)" / "Sessão de deload (até a 1ª série)" (travado depois da 1ª série, mensagem de bloqueio); "Encerrar semana de deload".
- [ ] Laboral (`LaboralExerciseCard`): selo "Laboral", "Aquecimento/alongamento sem progressão: conta só no tempo de treino.", "Concluir", "Pular".
- [ ] Cardio após força (`CardioAfterStrength`) e briefing do exercício: "Editar o fabricante exige conexão" (offline); alerta de atenção do briefing.
- [ ] Troca de equipamento/exercício (`EquipmentSubstituteModal`): título "Escolher equipamento" (obrigatório) ou "Trocar equipamento/exercício"; "Acrescentar <equipamento>"; nota por estrelas "Sua nota: ..." (também no `FreeformScreen`).
- [ ] Modo Intensivo: `IntensiveBriefing` (região "Briefing <técnica>"), `IntensiveBlock` (aria "Gravando o bloco"; ações "Trocar exercício", "Pular exercício", "Encerrar técnica"), `IntensiveSetEntry` ("Somar rep extra", "Remover rep extra", "Pular série"), `IntensiveRest` ("Descanso" ou "<passo> registrada", "Alvo prescrito:", "Repetições pendentes: confirme na revisão.", "Tentar de novo"), `IntensiveStageRest` (aria "Pausa: <restante>"), `IntensiveApplicationCard` ("Pular <aplicação>", desfazer ajuste), `IntensiveReview` (por série: reps, carga e RPE editáveis, "Corrigir série N", "Salvar"/"Salvando…", "rep extra/reps extras").
- [ ] Sincronização (`SyncIndicator`): selo azul ou laranja (laranja com erro), "Enviar agora", conflito: "Descartar" (órfão) ou "Manter o do servidor", "Reenviar com o próximo número".
- [ ] Encerramento (`WorkoutModeClient`): "Treino concluído", "Gerando resumo do treino com IA...", "Voltar aos treinos"; E "Não foi possível abrir o treino" + "Tentar de novo".

### 3.4 Planos de treino, lista (`/planos-treino`)
- [ ] Botão "Gerar novo plano" (`GenerateDraftModal`).
- [ ] Lista de fichas com excluir (confirmação); V: "Nenhum plano de treino gerado ainda."; E: "Erro ao carregar planos"/"Erro ao excluir".
- [ ] Seletor "Ciclo da rotação" (`RotationWeekSelect`).
- [ ] Modal de geração: Modelo de treino (atribuído), Slot do modelo, Academia, Data do plano, Hora pretendida, Objetivo (opcional), Descanso mínimo/máximo (s); geração assíncrona com acompanhamento; "A geração falhou"; resultado com Nome da ficha, Status, Exercícios, "Prévia de ativação muscular" e avisos de geração (`GenerationWarnings`: opção da rotação não usada, removidos por recuperação, removidos por falta de equipamento, dose reduzida, volume-alvo não atingido).
- [ ] V/E do modal: "Nenhum modelo de treino atribuído", "Erro ao carregar seus modelos", "Erro ao iniciar a geração", "Erro ao salvar".
- [ ] Mobile: `PlanosScreen`, `GerarPlanoView`.

### 3.5 Detalhe do plano (`/planos-treino/[id]`)
- [ ] Voltar; excluir ficha (confirmação).
- [ ] Campos: Nome da ficha, Status, Data do plano, Hora pretendida, Academia, Objetivo; salvar ("Ficha atualizada"); finalizar ("Ficha finalizada").
- [ ] Tabela de exercícios (`ExercisesTable`): reordenar (arrastar, mover para cima/baixo), nome, grupo muscular (não editável na ficha), trocar só o equipamento (`EquipmentSwapModal`), editar configuração avançada (`AdvancedConfigModal`: técnica avançada, nº de aplicações, pausa, aquecimento, série de ajuste, pico de contração), remover exercício, adicionar exercício; V: "Nenhum exercício nesta ficha ainda."
- [ ] Prévia de ativação muscular (`MuscleActivationPreview`); V: "Nenhum dado de ativação calculado."
- [ ] Recomendação de cardio da ficha (gerar; V: "Nenhuma recomendação de cardio gerada ainda..."; E: "Erro ao gerar recomendação") e excluir recomendação.
- [ ] E: "Erro ao carregar o plano", "Erro ao salvar", "Erro ao excluir".
- [ ] Mobile: `PlanoDetalheScreen`, `PlanExercisesEditor`.

### 3.6 Agente de Cardio (`/agente-cardio`)
- [ ] Seletor "Janela de contexto".
- [ ] Contexto: Intervals.icu, sono manual, zonas de FC, recuperação muscular (tabela Grupo muscular/Recuperação/Prontidão/Última sessão); avisos de ausência de dados ("Sem dados de Intervals.icu no período...", "Sem registros manuais de sono...", "Sem atividades ... com tempo em zona de FC", "Sem dados de recuperação muscular nos últimos 14 dias").
- [ ] Botão de gerar recomendação (assíncrono; E: "Erro ao iniciar a geração", "A geração falhou"); painel da recomendação (`CardioRecommendationPanel`).
- [ ] Histórico de recomendações; excluir com confirmação; V: "Nenhuma recomendação gerada ainda."
- [ ] E: "Erro ao carregar contexto", "Erro ao carregar histórico", "Erro ao excluir".
- [ ] Mobile: `AgenteCardioScreen`.

### 3.7 Insights (`/insights`)
Fonte lida por inteiro: `app/(app)/insights/page.tsx`.
- [ ] Título "Insights" e texto explicando que a resposta usa o pacote de dados da janela (mesmos números da visão geral) e o RAG.
- [ ] P: sem a permissão de insights (`useIaControls().canInsights`) o formulário some e aparece "Seu perfil não tem acesso à geração de insights."
- [ ] Seletor "Janela de análise" (7, 28, 90 e 180 dias; padrão 28 dias).
- [ ] Campo "Pergunta" (textarea, 3 linhas; valor inicial "Analise meu histórico recente de treino e sugira melhorias práticas.").
- [ ] Botão "Gerar insight" (desabilitado com pergunta vazia; loading durante a geração); envia só pergunta e janela, o servidor monta o pacote de dados.
- [ ] C: "Consultando a IA — pode levar alguns segundos..." (geração assíncrona: POST 202 com `job_id` + polling do job).
- [ ] E: alerta "Erro ao gerar insight" com a mensagem do erro; 503: "IA indisponível no momento".
- [ ] Resultado: cartão "Resultado" com a resposta em Markdown (`AiMarkdown`, carregado sob demanda e pré-carregado ao montar).
- [ ] Sem estado V próprio (antes de gerar, só o formulário). Sem histórico: o resultado vive só na mutação da tela.
- [ ] Mobile: `InsightsIaScreen` e `InsightsDashboardScreen` em `InsightsScreens.tsx` (ver 0.5), `AnaliseIaSnapshotMobile`.

### 3.8 Exercícios (`/exercicios`)
- [ ] Busca "Buscar exercício" (ex.: Puxada alta, Leg press).
- [ ] Tabela: Data, Atividade, Exercício, Séries, Reps, Carga de topo, Volume, RPE médio, RPE alto.
- [ ] Gráficos de progressão do exercício; V: "Nenhum registro encontrado para essa busca."; E: "Erro ao carregar progressão do exercício", "Gráficos indisponíveis".
- [ ] Mobile: `ExerciciosScreen`.

### 3.9 Volume por grupamento (`/volume-grupamentos`)
- [ ] Abas "Comparativos", "Tendência", "Mapa de calor".
- [ ] Controle "Granularidade".
- [ ] Gráficos "Repetições por ..." e "Variação por grupamento".
- [ ] Mapa de calor: "Visualizar por", "Sessão de treino" (placeholder "Selecione um dia de treino"), "Data de referência (últimos 7 dias)", "Mês".
- [ ] E: "Erro ao carregar volume por grupamento", "Erro ao carregar tendência de volume".
- [ ] Mobile: `VolumeScreen`.

### 3.10 Preferências de treino (`/preferencias-treino`)
- [ ] Seletor "Academia" (V: "Nenhuma academia") e busca ("Buscar").
- [ ] Lista de preferências de pares/exercícios com estrelas (`PairStarsControl`) e edição.
- [ ] Mobile: `PreferenciasScreen`, `PairPreferencesList`.

### 3.11 Academias (`/academias`, só-desktop)
- [ ] Cadastro de academia: "Nome" (ex.: Gaviões), "Academia avulsa (visita única...)" (alternar; clicar no selo torna recorrente), abre às / fecha às.
- [ ] Editar e excluir academia ("Editar academia", "Excluir academia"); confirmações "Confirmar exclusão" e "Confirmar desativação".
- [ ] Seleção de academia e matriz de equipamentos: colunas "Possui", "Foto", "Equipamento", "Fabricante"; editar fabricante nesta academia (salvar/cancelar).
- [ ] Equipamento recomendado/alternativos por grupo muscular: colunas "Grupo muscular", "Recomendado", "Alternativos".
- [ ] V: "Nenhuma academia cadastrada ainda.", "Nenhum equipamento no catálogo...", "Nenhum grupo muscular encontrado no catálogo canônico."
- [ ] Confirmação "Confirmar remoção".

---

## 4. Corpo e saúde

### 4.1 Indicadores físicos (`/indicadores-fisicos`)
Seções: Bioimpedância, Medidas de fita, Sono, Recuperação (Intervals), Esforço estimado.
- [ ] Bioimpedância: botão de novo lançamento (modal); campos Data, Horário, Peso, IMC, Gordura corporal %, subcutânea %, visceral (pts), Água %, Musc. esquelética %, Massa muscular, Massa livre de gordura, Massa de gordura, Massa óssea, TMB, Proteínas %, Idade metabólica, Observações.
- [ ] Bioimpedância: tabela com todas as colunas, ações Editar/Excluir (confirmação "Confirmar exclusão"); V: "Nenhum lançamento encontrado..."; E: "Erro ao carregar dados", "Erro ao excluir".
- [ ] Medidas de fita: formulário Data, Local, Valor (cm), Nota (opcional), "Medida no protocolo" (descrição: fora do protocolo = confiança baixa); lista "Últimas medidas" (Data, Local, cm, Protocolo, Nota) com "Apagar medida"; V: "Nenhuma medida registrada ainda."; E: "Não foi possível listar as medidas."
- [ ] Sono: novo lançamento (modal): Data, Duração (hh:mm), Regularidade %, Sono profundo, Sono REM, Despertares, Tempo acordado, Observações; tabela com Editar/Excluir; V/E análogos.
- [ ] Recuperação: seletor "Período"; "Histórico do Intervals.icu" (Data, CTL, ATL, TSB, Rampa, Preparo, Carga diária, HRV, FC repouso); V: "Nenhum dado sincronizado do Intervals.icu ainda."; E: "Erro ao carregar recuperação".
- [ ] Esforço estimado: EPOC 7 dias e PAI 7 dias (estimados) por data; V: "Sem atividades do Intervals.icu com tempo em zona de FC".
- [ ] Mobile: `IndicadoresScreen`.

### 4.2 Intervals.icu (`/intervals-icu`)
- [ ] Estado "Integração não configurada" com link para `/perfil`; E: "Erro ao verificar status", "Erro ao carregar dashboard".
- [ ] Seletor "Janela".
- [ ] Tabela de resumo diário (Data, Atividades, Minutos, Calorias, Distância km, Carga, FC média); V: "Nenhuma atividade no período selecionado."
- [ ] Tabela wellness (Data, CTL, ATL, TSB, FC repouso, HRV, Ramp rate); edição manual de FC de repouso e HRV (`WellnessManualCell`: marcador "Editado manualmente", limpar edição manual); V: "Nenhum dado de wellness no período selecionado."
- [ ] Tabela de atividades recentes (Data, Nome, Tipo, Minutos, Calorias, FC média, Carga); V: "Nenhuma atividade recente encontrada."
- [ ] Mobile: `IntervalsScreen`.

---

## 5. Nutrição (`/nutricao/*`)

Subnavegação (`NutritionSubnav`): Diário, Plano, Check-in, Alimentos, Receitas, Preferidos, Painel (link para `/dashboard/nutricao`). Mobile: `NutricaoNav`.

### 5.1 Diário (`/nutricao`)
- [ ] Cabeçalho do dia (`DayHeader`): navegar entre datas, botão "hoje"; faixa da semana (`WeekStrip`, "Sobre a semana").
- [ ] Seletor de usuário (`UserPicker`) quando aplicável.
- [ ] Ações: botões "Lançamento rápido" (`QuickEntryDialog`), interpretar refeição por texto/IA (`MealParseModal`, com foto ou imagem da galeria), foto, nova refeição.
- [ ] Lista de refeições (`MealList`, `MealCard`) com editor (`MealEditor`: buscar alimento, cadastrar novo alimento inline, porções, confira o alimento cadastrado).
- [ ] Alimentos favoritos como atalhos (`FavoriteShortcuts`).
- [ ] Cartão meta × consumido (`TargetVsIntakeCard`, `TargetBalanceRange`), energia do dia (`DayEnergySection`, `TdeeBreakdown`, `TrainingKcalRow`, `ActivityDayList`), energia adaptativa (`AdaptiveEnergyCard`, detalhes de cálculo e de qualidade), gráficos (`NutritionCharts`).
- [ ] Fechamento do dia (`DayClosureControl`), prioridade do dia (`DayPriorityBadge`), notas do dia (`DayNotesInput`), campos de check-in do dia (`CheckinDayField`).
- [ ] Cartão de check-in semanal com link para `/nutricao/checkin`.
- [ ] Leitura por código de barras (`BarcodeScanner`, `BarcodeLookup`: "Produto não encontrado"; `BarcodeConflictReview`).
- [ ] Limitações (`NutritionLimitations`).
- [ ] Mobile: `NutricaoDiarioScreen`; aba "Refeição" da barra inferior abre o fluxo de adicionar refeição.

Adendo ao Diário (componentes de `components/nutrition`, extração de rótulos e estados; ver "Não verificado"):
- [ ] `QuickEntryDialog` "Lançamento rápido": `QuickEntryForm` com "Nome" (limite de caracteres), "Hora", "Refeição" (placeholder "Escolha"), campos numéricos de nutrientes, seção expansível (seta gira), botões "Lançar" e "Cancelar"; `QuickEntryItemRow` ("Lançamento rápido", "Nome") mostra o item lançado na refeição.
- [ ] `MealCard`: botões "Editar refeição" e "Excluir refeição" (com aria), expandir/recolher itens (seta), "Avisos do item", origem da estimativa de IA (`AI_ESTIMATE_SOURCE`), natureza e slot da refeição (`MEAL_NATURE_OPTIONS`, `MEAL_SLOT_OPTIONS`), unidades (`UNIT_OPTIONS`).
- [ ] `DayClosureControl`: botão alterna "Fechei o dia" / "Reabrir o dia".
- [ ] `DayNotesInput`: campo "Anotação do dia", botão "Salvar dia", confirmação "Salvo."
- [ ] `CheckinDayField`: campo "Dia do check-in semanal".
- [ ] `FavoriteShortcuts`: região "Preferidos" com atalhos de um toque para lançar o favorito.
- [ ] `BarcodeScanner`: modal "Ler código de barras", instrução "Aponte a câmera para o código de barras da embalagem e mantenha o produto parado.", E "Câmera indisponível", botão "Digitar o código" (alternativa sem câmera), aria "Imagem da câmera para ler o código de barras".

### 5.2 Plano (`/nutricao/plano`)
- [ ] Campos do `PlanForm` (rótulos reais): "Estratégia" (placeholder "Escolha a estratégia"), "Nível avançado (superávit menor)", "Proteína (g/kg)", "Unidade da gordura" ("% das kcal" ou "g/kg") com "Gordura (g/kg)" ou "Gordura (% das kcal)", "Ritmo de perda (% do peso por semana)", "Superávit (% do gasto)", "Carboidrato mínimo (g/kg)", "Prioridade de macros", "Fórmula da TMB", "Gasto do treino", "Rotina fora do exercício", "Nível de atividade" (placeholder "Usar o do perfil"), "Calorias do relógio", "Refeições por dia", "% de gordura alvo", "Peso-alvo (kg)", "Definir as gramas manualmente" (com "Gramas manuais e treino", "Proteína (g)", "Carboidrato (g)", "Gordura (g)"), "Como definir o déficit" ("Percentual do gasto" ou "Ritmo de perda"), "Ajuste calórico percentual (% do gasto)", "Protocolo de pausa de dieta", "Dias de refeed na semana" (máximo fixo), "Observações"; botões "Cancelar" e "Salvar rascunho"; nota "O rascunho não muda nenhuma meta até ser publicado."; alerta "Avisos do rascunho salvo". Opções e limites vêm de constantes do backend (`NUTRITION_FORM_RANGES` etc.).
- [ ] `SubjectCard` (dados da pessoa no plano): "Sexo", "Idade", "Altura", "Peso", "% de gordura" (com método de medição), "Massa livre de gordura", "Nível de atividade", "TMB da balança".
- [ ] Plano atual (`MyPlanView`, `PlanSummary`), formulário (`PlanForm`; aviso "Avisos do rascunho salvo"; "Avisos do motor sobre as gramas").
- [ ] Prévia (`PlanPreview`), dias do ciclo (`PlanCycleDays`), metas semanais (`WeekTargetsTable`), comparação de planos (`PlanComparison`, `PlanComparisonChart`, "Comparação parcial"), curvas de projeção (`ProjectionCurvesChart`).
- [ ] Sugestão por IA (`PlanSuggestionPanel`: "Motivos apontados pela IA", "O motor não deixa publicar assim", "Avisos do motor").
- [ ] Histórico de planos (`PlanHistory`: ver e editar).
- [ ] Períodos de fase (`PhasePeriodsCard`): encerrar período (confirmação "Encerrar período").
- [ ] Publicar rascunho.
- [ ] Mobile: `NutricaoPlanoScreen`.

### 5.3 Check-in semanal (`/nutricao/checkin`)
- [ ] Revisão do check-in (`CheckinReview`), histórico (`CheckinHistory`), cartão (`CheckinCard`).
- [ ] V: "Ainda não há check-in"; E com botão de tentar de novo.
- [ ] Mobile: `NutricaoCheckinScreen`.

### 5.4 Alimentos (`/nutricao/alimentos`)
- [ ] Busca de alimentos (`FoodSearch`), índice alfabético (`FoodsAlphabet`), detalhe (`FoodDetailCard`, origem `FoodOriginBadge`, fontes `FieldSourcesNote`, citação `FoodCitationFooter`).
- [ ] Cadastro de alimento (`FoodRegistrationFlow`): abas Manual, Código de barras, Rótulo (foto, `LabelPhotoUpload`), USDA (`UsdaSearch`); "Confira", "Corrija antes de salvar", "Observações da leitura"; formulário (`FoodForm`) e porções (`PortionsEditor`); conclusão (`FoodRegistrationFinish`).
- [ ] Mobile: `NutricaoAlimentosScreen`.

### 5.5 Receitas (`/nutricao/receitas`)
- [ ] Escopo das receitas (segmentado), botão "Nova receita", lista com Abrir, Visualizar e arquivar (botão vermelho).
- [ ] Editor (`RecipeEditor`): ingredientes, publicar ("Publicar receita?"), atualizar ingredientes, "Rascunho neste aparelho", avisos e "Limitações do cálculo", confirmações "Sair sem salvar?"/"Descartar alterações?"; E: "Não foi possível publicar"/"concluir".
- [ ] Estados C: "Carregando as receitas"/"Carregando a receita".
- [ ] Mobile: `NutricaoReceitasScreen`.

### 5.6 Preferidos (`/nutricao/favoritos`)
- [ ] Gerenciar alimentos favoritos (`FavoritesManager`, botão salvar).
- [ ] Mobile: `NutricaoFavoritosScreen`.

---

## 6. Perfil e conta

### 6.1 Perfil (`/perfil`)
- [ ] Cartões: "Dados pessoais" (Nome completo, Email, Data de nascimento, Sexo, Altura, foto de perfil com upload), "Preferências" (Unidade da carga, Fuso horário, Nível de atividade), "Plano nutricional", "Cardio" (FCmáx), "Intervals.icu" (Athlete ID, ex.: i123456).
- [ ] Botão "Salvar perfil"; E: "Erro ao salvar", "Erro ao enviar foto", "Erro ao carregar perfil".
- [ ] Aviso "Troca de senha obrigatória" quando exigida.
- [ ] Troca de senha (`PasswordChangeCard`; E: "Erro ao trocar senha").
- [ ] Dispositivos (`DevicesCard`): novo dispositivo (nome, ex.: Amazfit Balance), token exibido uma vez ("Copie o token agora"), revogar com confirmação; V: "Nenhum dispositivo pareado."; E: "Erro ao carregar dispositivos".
- [ ] Conexões MCP (`McpTokensCard`): nova conexão (nome, domínios, "Permitir registrar dados (escrita)", validade em dias), exibir token e URL do servidor uma vez, revogar com confirmação; V: "Nenhuma conexão criada."; E: "Erro ao carregar conexões".
- [ ] Mobile: `PerfilScreen`.

### 6.2 Conectar (`/conectar`, `ConectarClient.tsx`)
Fonte lida por inteiro: `ConectarClient.tsx`. Entra por `/conectar?pedido=<id>` (OAuth do MCP). Mobile: sem tela própria (cai na página desktop).
- [ ] Cartão "Conectar aplicativo" (ícone de plugue).
- [ ] C: "Carregando pedido..." (`GET /oauth/authorize/requests/{id}`, sem retentativa).
- [ ] E: sem `pedido` na URL ou 404/410: "Pedido inválido ou expirado" ("Volte ao aplicativo que pediu a conexão e comece de novo."); 409: "Limite de conexões atingido" ("Revogue uma conexão existente em Perfil > Conexões MCP e tente de novo."); outros: "Não foi possível concluir" ("Tente novamente em instantes."). Amarelo nos dois primeiros, vermelho no genérico.
- [ ] Identidade do app: cliente verificado mostra "Domínio verificado: <host>" e "Domínio de retorno: <host>"; não verificado mostra selo amarelo "Não verificado", "<nome ou 'Aplicativo sem nome'> (nome informado pelo próprio aplicativo) quer acessar seus dados." e "O retorno será para:" com o host em destaque (quebra de linha em qualquer ponto); "domínio desconhecido" se vazio; linha "Site informado pelo aplicativo: <uri>" quando existe.
- [ ] Alerta amarelo "Só permita se você mesmo iniciou esta conexão agora."
- [ ] Checkboxes "Domínios": Treino, Nutrição, Evolução (todos marcados de início); desmarcar um domínio remove as seções de escrita dele.
- [ ] Campo de seções de escrita (`WriteSectionsField`, de `perfil/McpTokensCard`) só quando o app pediu escrita (`write_requested`); o corpo enviado só leva escrita se pedida e só nas seções dos domínios marcados.
- [ ] Botões "Negar" (envia `approve:false`, sem domínios) e "Permitir" (desabilitado sem nenhum domínio); ambos travam durante o envio e após sucesso; sucesso redireciona o navegador para `redirect_url`.

---

## 7. Administração e catálogos (todas só-desktop no celular, salvo Usuários)

### 7.1 Usuários (`/usuarios`)
- [ ] Botão de novo usuário (modal "Novo usuário": Username, Nome completo, Email, Papel).
- [ ] Tabela com editar ("Editar usuário": Nome completo, Email, Data de nascimento, Sexo, Papel, "Conta ativa"), resetar senha, desativar (confirmação "Confirmar desativação"; não pode desativar a própria conta; "Use 'Meu perfil' para trocar a própria senha").
- [ ] V: "Nenhum usuário cadastrado ainda."
- [ ] Mobile: `UsuariosScreen` (única admin com tela mobile).

### 7.2 Grupos e acessos (`/grupos-acessos`)
- [ ] Abas "Grupos" e "Vínculos".
- [ ] Lista de grupos ("Grupos"; V: "Nenhum grupo cadastrado."), botão novo grupo (modal "Novo grupo": Chave ex.: coordenacao_treino, Nome, Descrição).
- [ ] Aviso "Descartar alterações?" ao trocar de grupo com edição pendente.
- [ ] Detalhe do grupo: editar (Nome, Descrição), excluir (confirmação; bloqueado enquanto há membros: "Remova os membros antes de excluir").
- [ ] Abas do grupo: Concessões (matriz de recursos x ações x escopo; restaurar; salvar; confirmação "Confirmar concessões com aviso"; V: "Nenhum recurso disponível para concessão."), Membros (adicionar membro; remover do grupo; V: "Nenhum membro."), Auditoria (V: "Nenhum registro de auditoria.").
- [ ] Vínculos treinador-aluno: filtro de status, botão novo vínculo (modal "Novo vínculo treinador–aluno": Treinador, Aluno), ações por vínculo, encerrar ("Encerrar vínculo?"); V: "Nenhum vínculo ...".

### 7.3 Regras de carga (`/regras-carga`)
- [ ] Editor de regras: lista reordenável por arrastar ("Regras (arraste para mudar a ordem)"); V: "Nenhuma regra: adicione ao menos uma."
- [ ] Cartão de regra: condições em grupos (junção E/OU, duplicar e remover grupo/condição; variável, escopo, operador, valor, valor final, limitar pelo RPE planejado da série), ação, magnitude e tipo de magnitude, duplicar e remover regra.
- [ ] "Parâmetros globais": piso de reps, teto de reps, notas desta versão.
- [ ] "Simular uma série": série nº, fadiga, reps, RPE, teto de RPE, RPE planejado/alvo, série anterior, carga, alvo do motor, passo do equipamento, dor muscular e articular; resultado e "Nenhuma regra casou: ...".
- [ ] "Histórico de versões" (V: "Nenhuma versão publicada: vale o padrão do sistema."), carregar padrão no editor ("Padrão carregado no editor"), publicar ("Publicar regras de carga").
- [ ] Alertas: "Revise os campos", "O motor recusa este conjunto", "Avisos do motor", "Não foi possível concluir".

### 7.4 Metas de ativação (`/metas-ativacao`, `[id]`)
- [ ] Lista de metas (V: "Nenhuma meta de ativação cadastrada ainda."), criar, excluir (confirmação).
- [ ] Builder `[id]`: voltar, Nome, Descrição, adicionar grupo muscular, mínimo/alvo/máximo por grupo, remover meta; V: "Nenhuma meta configurada ainda..."; aviso de que grupos com tudo 0 não são salvos.

### 7.5 Modelos de treino, lista (`/modelos-treino`, só-desktop)
- [ ] Busca por nome, filtros de modo e status, chip "Só os meus".
- [ ] Linha: versão vigente, indicador de rascunho não publicado, menu de ações (atribuir a usuários, abrir, diagnóstico, excluir).
- [ ] "Gerar modelo automaticamente" (`PeriodizationModal`): fontes de metodologia, perfil de Metas de Ativação, modo de volume, contagem do volume, dias (slots) por ciclo, objetivo, cardio no modelo, instruções livres; resultado e erros ("A geração não foi concluída", "Nenhum modelo foi criado").
- [ ] Atribuir (`AssignTemplateModal`: seleção de usuários, "Seguindo este modelo hoje", "Já seguiram este modelo").
- [ ] V: "Nenhum modelo corresponde aos filtros." / "Nenhum modelo de treino cadastrado ainda."; confirmação "Confirmar exclusão".

### 7.6 Editor de modelo (`/modelos-treino/[id]`)
- [ ] Cabeçalho (`DesktopEditorHeader`): voltar, nome editável, vistas do editor (semana, comparar, análises, config), salvar rascunho e publicar, menu (atribuir, abrir plano, diagnóstico, excluir).
- [ ] Banner de rascunho (`TemplateDraftBanner`, descartar) e aviso "Rascunho ainda não salvo"; guarda "Descartar alterações".
- [ ] Configurações: Nome, Visibilidade, Descrição, Meta de ativação associada, Modo de volume, Contagem do volume, Objetivo, motor (`TrainingEngineSelect`, confirmar troca), seções (`TemplateSettingsView`).
- [ ] Semana/grade (`WeekOverview`, `SlotEditor`): adicionar/remover/mover/duplicar dia, nome do slot, tipo, objetivo do dia, dia da semana informativo, séries por grupo, tempo total estimado, adicionar item (equipamento, grupo muscular, cardio), arrastar para reordenar, V: "Nenhum dia no ciclo ainda." e "Nenhum item neste slot ainda."
- [ ] Itens: cartão por equipamento/série (`EquipmentSeriesItemCard`), por orçamento % (`PercentBudgetItemCard`: % meta mín./máx.), formulário (`ItemEditForm`: plano por série, prescrição, intensidade, aquecimento, série de ajuste, técnica avançada, pico de contração), plano por série (`StrengthSetPlanTable`: estruturas prontas, usar % ou kg, adicionar série/aquecimento, "Substituir as séries?"), RPE esperado por série, objetivo do item, prescrição de cardio, alternativas do item, priorizado (máx. 3 por slot), painel lateral (editar/remover), foto ampliável do equipamento.
- [ ] Avisos: segurança por item (`ItemSafetyWarnings`, `RedundancyWarning`), cobertura de volume não bloqueante, "Nenhum alerta de segurança ou de cobertura...", diagnóstico de redundância (`RedundancyDiagnosticPanel`), preenchimento em lote de % (`SlotBatchPctShortcut`).
- [ ] Painéis: volume por metodologia (`MethodologyVolumePanel/Table`, intenção declarada, grupos-alvo), intensidade x densidade (`IntensityDensityTable`), prévia semanal de ativação (`WeeklyActivationPreviewTable`), justificativa e fontes do rascunho de IA (`PeriodizationDraftPanel`), comparar dias/semanas (`CompareDays`, `CompareWeeks`: modo, dias, vista).
- [ ] Histórico de versões (`TemplateVersionHistory`: "Mostrar arquivadas", reverter, "Reversão bloqueada"; V: "Nenhuma versão registrada ainda.").
- [ ] Controles de linhas/colunas da grade; confirmações de remover dia e exercício.

Adendo (rótulos de expressão JSX e teclado). Fonte: extração de strings de `DesktopEditorHeader`, `WeekOverview`, `SlotEditor`, `ItemEditForm`, `EquipmentSeriesItemCard`, `SlotBatchPctShortcut` (não lidos linha a linha; ver "Não verificado").
- [ ] Teclado: sem atalhos globais no editor. Enter no nome do modelo (`DesktopEditorHeader`) e no nome do slot (`WeekOverview`) tira o foco e confirma; Enter e Espaço no cartão do item (`WeekOverview`) o selecionam/abrem. Arrastar para reordenar usa a alça "Arrastar para reordenar" (mouse/toque; mover por botões como alternativa).
- [ ] Cabeçalho: aria "Voltar", "Nome do modelo" e "Editar nome do modelo"; região "Vistas do editor" com "Semana", "Comparar", "Análises", "Configurações".
- [ ] Slot (`SlotEditor`): "Nome do slot", "Tipo" (`SLOT_TYPE_OPTIONS`), dia da semana informativo (`WEEKDAY_OPTIONS`), "Tempo total de treino estimado", "Séries por grupo muscular", botões "Mover para cima", "Mover para baixo", "Remover slot", "Expandir slot"/"Recolher slot", "Expandir cards"/"Recolher cards"; selo "Descanso" para slot de descanso; "Sem exercícios"; aviso "Há itens deste slot com aviso de segurança — expanda o slot para ver."
- [ ] Item por equipamento (`EquipmentSeriesItemCard`): "Equipamento" (ou "Carregando equipamento…"), "Grupo muscular" ("Selecione..."), "Equipamento — Exercício" ("Selecione o grupo primeiro"), "Medida", "Séries de trabalho", "Reps", "Tempo por série (s)", "Janela (s, opcional)" (placeholder "livre"), "Descanso (s)", "Priorizado", selo "Cardio", "Remover item", "Ampliar foto do equipamento", "Revisar" (aviso de segurança), "Técnica avançada / aquecimento / ajuste"; bloco "Configurações avançadas (opcionais)": "Técnica avançada" (placeholder "Nenhuma"), "Nº de aplicações", "Pausa (segundos)", "Aquecimento" (séries, reps, descanso), "Série de ajuste" (séries, reps, descanso), "Pico de contração" (segundos).
- [ ] Item em edição (`ItemEditForm`): "Trocar" (equipamento), seções (accordion) "Plano por série", "Prescrição" ("Tipo", "Grupo muscular", "Séries", "Reps", "% meta mín.", "% meta máx."; aviso de que o motor v2 ignora "Séries" quando há Meta de Ativação, o volume vem do orçamento %), "Intensidade", "Aquecimento", "Série de ajuste" (cada campo com aria próprio: "Séries de aquecimento", "Reps do aquecimento", "Descanso do aquecimento (s)", "Séries de ajuste", "Reps da série de ajuste", "Descanso da série de ajuste (s)", "Segundos do pico de contração"); aviso "Sem ativação calculada para este exercício ainda."
- [ ] Preenchimento em lote (`SlotBatchPctShortcut`): "Min % (lote)", "Max % (lote)", "Aplicar", selo "Alteração pendente"; copia o % para os grupos do slot, não salva.

### 7.7 Diagnóstico de volume (`/diagnostico-volume/[templateId]`)
- [ ] Controles: Intenção, Grupos-alvo da especialização, restaurar, comparar modos de contagem (`CountingModeComparisonSection`: Grupo/bloco, Transição).
- [ ] Alerta "Itens que a metodologia não enxerga por completo"; V: "Nenhum item invisível...", "Nenhum grupo muda de status ou de frequência entre os modos.", "Nenhum grupo com trabalho contado em nenhum dos modos."

### 7.8 Domínio de exercícios (`/dominio-exercicios`)
- [ ] Abas: Exercícios, Equipamentos, Mapeamentos externos, Grupos musculares, Macro-grupos, Sem classificação.
- [ ] Exercícios: buscar, novo exercício (modal), editar, duplicar (`DuplicateExerciseModal`), gaveta de detalhe (`ExerciseDetailDrawer`: apelidos, vínculo de equipamentos, contribuições musculares, mapeamentos externos, descrição de execução, card de execução com fotos de referência e geração por IA e revisão/publicação/descarte, segurança do par); "Medida padrão da série"; indicador "Sem progressão: Concluir/Pular no Modo Treino".
- [ ] Equipamentos (tipos): novo tipo, excluir ("Excluir tipo de equipamento").
- [ ] Mapeamentos externos: atualizar, adicionar, excluir, filtros; V: "Nenhum mapeamento externo encontrado..."
- [ ] Grupos musculares: novo, editar; V: "Nenhum grupo muscular cadastrado."
- [ ] Macro-grupos (`VolumeClassesPanel`): novo, excluir, salvar alterações.
- [ ] Sem classificação: lista paginada ("Página anterior"/"Próxima página"), associar exercício canônico (`UnmappedExercisesAssociation`).
- [ ] Painel de backfill de descrições de execução.
- [ ] P: botões "novo" aparecem desabilitados sem permissão de escrita; acesso à rota só admin (`AdminOnlyRoute`).

### 7.9 Equipamentos x Exercícios (`/equipamentos-exercicios`)
- [ ] Abas: Associações, Associação em massa, Catálogo de equipamentos, Segurança, Perfis de resistência.
- [ ] Associações: filtros, nova associação (modal), remover (confirmação "Confirmar remoção"); V: "Nenhuma associação encontrada para os filtros...".
- [ ] Associação em massa: seleção de grupo, equipamentos e exercícios; "Nenhuma alteração pendente."
- [ ] Catálogo: novo equipamento, apelidos (adicionar/listar), excluir; fotos (`EquipmentPhoto`).
- [ ] Segurança (`EquipmentSafetyTab`): editar e salvar por equipamento.
- [ ] Perfis de resistência: sugerir por IA em lote (limite), selecionar pares, limpar seleção, salvar; V: "Nenhum par pendente para sugerir."/"Nenhum par encontrado com esses filtros."
- [ ] P: botões desabilitados sem escrita.

---

## 8. Componentes transversais usados por várias telas
- [ ] `RecoverableError` (erro com "tentar de novo"), `TablePager`, `UserAvatar`, `GymLogo`, `EquipmentPhoto`, `TrainingGoalBadge`.
- [ ] `MuscleBodyMap`/`BodyMapFigure` (mapa corporal) e `MuscleActivationTable`.
- [ ] `SafeMarkdown`/`LazyMarkdown`/`AiMarkdown` (render de Markdown sanitizado).
- [ ] PWA: `InstallBanner`, `UpdateNotice`, `PwaProvider`.
- [ ] `NewWorkoutModal` (criar treino), `exercise-association/*` (associar exercício canônico).
- [ ] `PublicAuthShell` (casca das telas públicas) e `AdminOnlyRoute` (bloqueio por papel).
- [ ] `charts/ChartPlaceholder`, `UnifiedE1rmChart`.

---

## Não verificado
Segunda passada (lacunas da fase 1). Resolvido: registry mobile aberto (seção 0.5), `/insights`, `/conectar` e `/dashboard/exercicios/[exerciseId]` lidos por inteiro (ação destrutiva = "Reiniciar progressão"), adendos de rótulos e teclado no Modo Treino e no editor de modelos, componentes de nutrição principais.
- Não consegui rodar `graphify query` (a ferramenta de shell não estava disponível a este agente); a localização das telas foi feita por busca direta de arquivos no worktree. Grafo não consultado.
- Leitura integral de arquivo: `AppShellLayout`, `(app)/layout`, `nav-items`, `MobileShell`, `MoreSheet`, os 3 registries, `ExerciseProgressClient`, `insights/page.tsx`, `ConectarClient`, `EvolucaoHub`, `MobileHome`, `ContextoScreen` (folha de registro) e trecho de `IntervalsScreen`. O resto foi por extração de strings (`title`, `label`, `placeholder`, `aria-label`, texto de botão, ternários de rótulo) e leitura dirigida.
- NÃO lidos por inteiro, apesar de serem as telas mais críticas: `PlanExecutionScreen.tsx` (mais de 2.300 linhas), `SetLoggerCard.tsx` (mais de 1.400), `FreeformScreen`, `ExerciseBriefingScreen`, `EquipmentSubstituteModal`, e no editor de modelos `WeekOverview`, `SlotEditor`, `ItemEditForm`, `TemplateSettingsView`, `StrengthSetPlanTable`, `CompareDays/Weeks`, painéis de metodologia. Regras condicionais (quando cada botão aparece, ordem de exibição, mensagens montadas por função em `lib/`) podem estar omitidas. Strings vindas de constantes importadas (`lib/*`) aparecem só pelo nome.
- Teclado: a busca por `onKeyDown`, `keydown`, `useHotkeys` e `e.key` cobriu `frontend/src` inteiro, mas só os 70 primeiros resultados foram vistos (limite de saída); atalhos fora desses 70 podem faltar. Conclusão provisória: não há atalho global em Modo Treino nem no editor.
- Telas mobile (0.5): conteúdo extraído por títulos, folhas, mutações e estados vazios, não lido linha a linha. Não abri `CorpoScreen`, `CicloScreen`, `EngineScreen`, `DataQualityScreen`, `MusculosScreen`, `ProgressaoScreen`, `RecoveryScreen`, `RelatoriosScreen`, `CardioScreen` além dos títulos; nem `HistoricoScreen`, `TreinoDetalheScreen`, `PlanoDetalheScreen`, `PlanExercisesEditor`, `GerarPlanoView`, `ExerciciosScreen` além de rótulos e mensagens de erro. Também não abri `AnaliseIaSnapshotMobile` nem `InsightsScreens` além das partes citadas.
- Componentes de nutrição NÃO detalhados: `MealEditor`, `MealParseModal`, `FoodForm`, `FoodRegistrationFlow`, `RecipeEditor`, `PlanSuggestionPanel`, `PlanHistory`, `PhasePeriodsCard`, `CheckinReview`, `CheckinHistory`, `AdaptiveEnergyCard`, `DayEnergySection`, `TargetVsIntakeCard`, `UsdaSearch`, `LabelPhotoUpload`, `BarcodeLookup`, `BarcodeConflictReview`, `PortionsEditor`, `WeekTargetsTable`. Os rótulos do `QuickEntryForm` e do `PlanForm` foram extraídos por regex, sem os campos de nutrientes (`NUTRIENT_FIELDS`, `QUICK_ENTRY_NUMERIC_FIELDS`) nem os textos de dica.
- Estados P (sem permissão) por tela só foram confirmados no menu (`nav-items`), em Domínio/Equipamentos (botões desabilitados), em `/insights` e na ação "Reiniciar progressão"; o comportamento de acesso direto por URL a cada rota sem permissão não foi verificado. O backend é a barreira.
- Subrotas de `nutricao` (`AlimentosClient`, `PlanoClient`, `ReceitasClient`, `CheckinClient`) não foram abertas; só os componentes e as telas mobile que as envolvem.
- Não abri `PwaProvider`, `TurnstileWidget` nem `LegacyPathRedirect` além do nome e uso. Textos de `error.tsx` e `not-found` globais não foram verificados.
- Comportamento em runtime (carregamento real, breakpoints exatos além de `sm` do Mantine) não foi executado nem visualizado.
