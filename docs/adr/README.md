# Registros de decisão arquitetural (ADR)

Decisões de arquitetura e de contrato do MuscleFit ficam aqui, uma por arquivo, numeradas em sequência (`NNNN-slug.md`).

## Formato

Cada ADR tem estas seções, nesta ordem:

- **Contexto**: o problema e as restrições reais (com arquivos e linhas verificáveis).
- **Alternativas consideradas**: o que foi avaliado e por que não foi escolhido.
- **Decisão**: o que foi decidido, em uma frase quando possível.
- **Trade-offs**: o que se ganha e o que se paga.
- **Consequências**: efeitos práticos para o código, a operação e as próximas decisões.
- **Status**: `Proposta`, `Aceita`, `Substituída por NNNN` ou `Revogada`.
- **Data**.

Uma ADR não é reescrita para mudar de decisão. Se a decisão mudar, cria-se uma nova ADR que substitui a anterior, e a antiga recebe o status `Substituída por NNNN`.

## Índice

| Nº | Título | Status | Data |
|---|---|---|---|
| [0001](0001-selecao-layout-mobile-por-viewport.md) | Seleção de layout mobile por viewport, com feature flag e shell carregado sob demanda | Aceita | 2026-11-02 |
| [0002](0002-persistencia-offline-indexeddb-fila-client-key.md) | Persistência offline em IndexedDB por usuário e fila idempotente por `client_key` | Aceita | 2026-11-02 |
| [0003](0003-service-worker-manual-allowlist-atualizacao-segura.md) | Service worker escrito à mão, com allowlist de cache e atualização segura | Aceita | 2026-11-02 |
| [0004](0004-navegacao-iphone-e-secoes-so-desktop.md) | Navegação do iPhone (tab bar de 5 abas, hub Evolução) e seções só do computador | Aceita | 2026-11-03 |
| [0005](0005-gasto-energetico-adaptativo-quarto-modo-em-sombra.md) | Gasto energético adaptativo como 4º modo, em sombra primeiro | Aceita | 2026-11-05 |
| [0006](0006-cards-fotorrealistas-v3.md) | Cards de exercício fotorrealistas (V3), com duas cenas e fotos de referência do admin | Aceita | 2026-11-06 |
| [0007](0007-gordura-percentual-configurado-no-ciclo.md) | Gordura segue a fração configurada das kcal finais do dia (inclusive no ciclo de carbo) | Aceita | 2026-11-08 |
| [0008](0008-gasto-explicito-desconta-repouso-da-sessao.md) | O gasto explícito/automático desconta o repouso da janela do treino | Aceita | 2026-11-08 |
| [0009](0009-proteina-do-corte-sobre-o-peso-total.md) | Proteína do corte em g/kg de peso total (nutrition-v4) | Aceita | 2026-11-08 |
| [0010](0010-regras-de-carga-como-formula-com-condicionais.md) | Regras de carga da próxima série como fórmula com condições E/OU (next-set-load-rules-v2) | Aceita | 2026-11-08 |
| [0011](0011-permissoes-por-grupos-rbac.md) | Permissões por grupos (RBAC) como fundação da monetização: concessões aditivas de recurso × ação × escopo | Aceita | 2026-11-10 |
| [0012](0012-escopo-das-leituras-de-progressao.md) | Escopo das leituras de progressão (issue #152) | Aceita | 2026-11-15 |
| [0013](0013-rpe-esperado-por-serie.md) | RPE esperado por série no Modelo de treino (issue #146) | Aceita | 2026-11-15 |
| [0014](0014-contexto-de-equipamento-e-calibracao.md) | Contexto de equipamento (máquina por academia) e calibração após troca (issue #188) | Aceita | 2026-11-16 |
| [0015](0015-progressao-fonte-unica-no-motor.md) | Progressão com fonte única no motor (issue #188) | Aceita | 2026-11-16 |
| [0016](0016-kcal-do-intervals-ativa-por-padrao.md) | A kcal informada do Intervals é calorie ativa por padrão (nutrition-v5, issue #138) | Aceita | 2026-11-17 |
| [0017](0017-aprimoramento-de-tecnica-fora-da-progressao.md) | Execução marcada como aprimoramento de técnica fica fora de progressão, calibração, recorde, e1RM e referência de carga; conta para volume, recuperação e tempo (issue #196) | Aceita | 2026-11-18 |
| [0018](0018-edicao-de-treino-encerrado-e-reavaliacao.md) | Edição de treino encerrado pelo Registro e reavaliação da progressão (issues #215, #216 e #219) | Aceita | 2026-11-19 |
| [0019](0019-campos-do-treino-editaveis-depois-do-treino.md) | Tipo de série, medida, dor por série e objetivo editáveis depois do treino pelo Registro (issue #219, lote 2) | Aceita | 2026-11-19 |
| [0020](0020-tecnica-ate-a-serie-de-trabalho-e-encerrar-treino.md) | Marca de técnica até a 1ª série de trabalho, encerrar treino entre séries e dor zero sem dor (issues #213 e #211) | Aceita | 2026-11-19 |
| [0021](0021-continuacao-por-troca-de-equipamento-cria-exercicio-proprio.md) | Continuação por troca de equipamento cria exercício próprio (issues #225 e #204) | Aceita | 2026-11-19 |
| [0022](0022-gvt-reps-do-protocolo-e-grupo-travado-na-criacao-da-ficha.md) | GVT com as reps do protocolo, técnica só de séries mantida sem trabalho direto, trava de grupo na criação da ficha e vínculo da geração (issues #224 e #178) | Aceita | 2026-11-19 |
| [0023](0023-pendencias-de-nutricao-208-202-200.md) | Pendências de nutrição: busca por marca e listagem por letra, voltar do cabeçalho mobile, guarda do modo de caloria e mensagem do 422 na tela web (issues #208, #202, #200 e #229) | Aceita | 2026-11-20 |
| [0024](0024-rpe-por-serie-saneamento-da-ia-e-acabamentos.md) | RPE por série com saneamento da saída da IA e acabamentos da ficha e do Modelo (issues #183 e #184) | Aceita | 2026-11-20 |
| [0025](0025-tendencia-da-janela-e-escopo-na-analise-por-ia.md) | Tendência da janela do exercício (segunda leitura, metades do e1RM) e escopo do snapshot da análise por IA (issues #176 e #177) | Aceita | 2026-11-20 |
| [0026](0026-rpe-esperado-gravado-na-serie-e-comparacao.md) | RPE esperado gravado na série e comparação com o realizado (issue #182) | Aceita | 2026-11-20 |
| [0027](0027-seletor-de-equipamento-no-modo-treino.md) | Seletor de equipamento no Modo Treino, validação do equipamento da sessão e convenção de carga nas opções (issue #163, primeira parte) | Aceita | 2026-11-20 |
| [0028](0028-catalogo-global-no-seletor-de-equipamento.md) | Catálogo global no seletor de equipamento e acréscimo à academia com permissão (issue #163, segunda parte) | Aceita | 2026-11-20 |
| [0029](0029-ciclo-de-carboidratos-com-compensacao-em-gordura.md) | Ciclo de carboidratos com compensação em gordura, política opcional sem migração (issue #242) | Aceita | 2026-11-20 |
| [0030](0030-rpe-esperado-x-realizado-no-relatorio.md) | RPE esperado × realizado no relatório em Markdown, por sessão, com a contagem do dono (issue #241) | Aceita | 2026-11-20 |
| [0031](0031-erro-de-tela-movel-nao-derruba-o-app.md) | Erro de tela móvel não derruba o app e digitação no check-in não dispara erro (issue #250) | Aceita | 2026-11-21 |
| [0032](0032-permissao-propria-para-acrescentar-equipamento-a-academia.md) | Permissão própria para acrescentar equipamento à academia, com migração 122 de concessões (issue #246) | Aceita | 2026-11-22 |
| [0033](0033-politica-do-ciclo-em-coluna-propria-e-lembrada-com-o-ciclo-desligado.md) | Política do ciclo em coluna própria (migração 123) e lembrada com o ciclo desligado; supera partes da 0029 (issue #248) | Aceita | 2026-11-22 |
| [0034](0034-prioridade-do-dia-no-diario-da-nutricao.md) | Prioridade nutricional do dia no diário da nutrição, no dono do ciclo; `nutrition-v6` (issue #272) | Aceita | 2026-11-22 |
| [0035](0035-receitas-como-alimento-composto.md) | Receitas como alimento composto (`source='recipe'`), com motor próprio e migração 125; primeira fatia do backend (issue #286) | Aceita | 2026-11-23 |
| [0036](0036-perfis-de-resistencia-do-par-exercicio-equipamento.md) | Perfis de resistência do par exercício+equipamento, com vocabulário controlado e revisão humana; fatia 1, parte A (migração 126, issue #288) | Aceita | 2026-11-23 |
| [0037](0037-foto-do-prato-v2-evidencia-por-item.md) | Foto do prato v2, com dicas da pessoa e evidência por item (issue #323, fase A) | Aceita | 2026-11-26 |
| [0038](0038-foto-do-prato-openai-com-fallback-haiku.md) | Foto do prato com OpenAI primária e fallback Haiku, após benchmark de modelos (issue #326) | Aceita | 2026-11-28 |
| [0039](0039-alternativas-por-posicao-com-rotacao-semanal.md) | Alternativas por posição do slot de Modelo com rotação semanal calculada; fases A e B (issue #356); parte da semana do calendário: Substituída por [0070](0070-rotacao-por-ciclo.md) | Aceita | 2026-11-28 |
| [0040](0040-gasto-adaptativo-provisorio-no-mesmo-dia.md) | Gasto adaptativo com ajuste provisório pela atividade do mesmo dia (issue #364) | Aceita | 2026-11-28 |
| [0041](0041-balanco-percentual-com-proteina-e-gordura-por-kg.md) | Balanço calórico percentual com proteína e gordura em g/kg, persistido em `manual_targets_json` sem migração (issue #372) | Aceita | 2026-11-29 |
| [0042](0042-estimador-adaptativo-v3.md) | Estimador adaptativo v3: janela de 28 dias com ampliação para 42, regressão sobre pesagens reais, cobertura de consumo, qualidade e incerteza em kcal (issue #385, L92) | Aceita; mistura da base revista pela [0076](0076-adaptive-v5-sem-ancora-da-formula.md) | 2026-11-29 |
| [0043](0043-eventos-de-plano-no-estimador-adaptativo.md) | Eventos de plano (troca de estratégia e mudança de meta) no estimador adaptativo: degrau de peso por evento conhecido, `adaptive-v4`, em sombra (issue #385, L93a) | Aceita | 2026-11-29 |
| [0044](0044-fases-refeed-e-diet-break.md) | Fases de refeed e diet break (padrão do plano e períodos com data) na meta e no estimador adaptativo: pesagens do dia de fase e do assentamento fora do cálculo; o consumo entra, `adaptive-v5`, em sombra (issue #385, L93c1); versão vigente `adaptive-v5.1` ([0076](0076-adaptive-v5-sem-ancora-da-formula.md)) | Aceita | 2026-11-30 |
| [0045](0045-registro-de-refeed-e-diet-break.md) | Registro de refeed e diet break: padrão no plano e períodos com data (migração 128), âncora, uma fase só para a meta e o estimador, rotas e telas (issue #385, L93c2) | Aceita | 2026-11-30 |
| [0046](0046-revisao-semanal-no-adaptativo.md) | Revisão semanal reconciliada com o plano adaptativo e o modo percentual: ritmo real pela inclinação do estimador, faixas por modo, travas e confirmação em 2 semanas, passo convertido no parâmetro (issue #385, L93d) | Aceita | 2026-11-30 |
| [0047](0047-limites-finais-da-meta-e-ciclo.md) | Limites finais da meta e amplitude do ciclo: déficit diário máximo de 20% do gasto previsto (`CUT_MAX_DEFICIT_SHARE`), amplitude do ciclo de carboidrato reduzida até caber, conflito visível, `nutrition-v9` (issue #385, L94) | Aceita | 2026-11-30 |
| [0048](0048-treino-previsto-na-meta-do-dia.md) | Treino previsto na meta do dia: botão "Vou treinar hoje" e início do treino gravam um retrato; fórmula soma o previsto, adaptativo usa a diferença do histórico; só hoje, sem retrato nada muda (issue #385 §5, L95a) | Aceita | 2026-11-30 |
| [0049](0049-atividade-apos-o-congelamento.md) | Atividade fora da meta congelada: a meta não reabre; o dia mostra "Atividade que não entrou na meta deste dia: +X kcal" (explícito e adaptativo, limiar `LATE_ACTIVITY_MIN_KCAL`), sem mudar meta, hash nem `ENGINE_VERSION` (issue #385 §5, L95b) | Aceita | 2026-11-30 |
| [0050](0050-resumo-explicavel-do-estimador.md) | Resumo explicável do estimador: `labels.adaptive_explanation` como contrato único de check-in (`estimator` congelado), relatório e tela; só exibição, sem mudar cálculo, meta nem hash (issue #385 §9 e §3, L96a) | Aceita | 2026-11-30 |
| [0051](0051-servidor-mcp-token-pessoal.md) | Servidor MCP somente leitura com token pessoal, revogado na troca de senha e no reset (issue #417, lote 1) | Aceita | 2026-12-01 |
| [0052](0052-mcp-escrita-idempotencia.md) | Escrita pelo servidor MCP com token de escrita, chave de idempotência obrigatória, criação que só cria e correção com versão, e auditoria em `mcp_write_log` (issue #417, lote 2) | Aceita | 2026-12-02 |
| [0053](0053-mcp-treino-ao-vivo.md) | Treino ao vivo pelo servidor MCP: leitura da sessão ativa e por id, sessão ativa única pelo MCP, série com versão técnica (hash) e `client_key` derivado da chave (issue #417, lote 3) | Aceita | 2026-12-03 |
| [0054](0054-mcp-oauth.md) | OAuth 2.1 do servidor MCP para o claude.ai e o app do Claude: servidor de autorização próprio com consentimento, tokens opacos com rotação e detecção de reuso, CIMD com proteção SSRF e limite por IP (issue #417, lote 4) | Aceita | 2026-12-03 |
| [0055](0055-mcp-resposta-compacta.md) | Resposta do servidor MCP no texto canônico, com formato compacto sem perda, paginação com `next_offset` e teto sem truncar (issue #431) | Aceita | 2026-12-04 |
| [0056](0056-reiniciar-progressao-por-exercicio.md) | Reiniciar a progressão por exercício canônico: tabela de reinícios, corte composto no predicado-dono, apagamento transacional das trilhas, sem reavaliação síncrona, e rota `POST /exercises/{id}/progression-reset` (issue #421) | Aceita | 2026-12-04 |
| [0057](0057-gordura-por-kg-em-todos-os-modos.md) | Gordura em g/kg em todos os modos do plano (issue #450) | Proposta | 2026-12-05 |
| [0058](0058-codigo-de-barras-revisar-antes-de-gravar.md) | Código de barras: o GET devolve só a prévia do OFF sem gravar; o POST confirma e grava o alimento público e editável como cadastro comum (permissão editar); a cota diária limita confirmações gravadas (GET e POST) (issues #443, #444, #445) | Aceita | 2026-12-05 |
| [0059](0059-atividade-importada-conta-como-treino-realizado.md) | Atividade importada do Intervals que conta no dia é treino realizado: substitui o previsto no card e no ajuste de energia, sem virar dia de treino do ciclo | Aceita | 2026-12-06 |
| [0060](0060-equipamento-unico-por-nome-e-fabricante.md) | Equipamento único por nome e fabricante: índice funcional (migração 135) no lugar de UNIQUE(name) | Aceita | 2026-12-06 |
| [0061](0061-mcp-oauth-renovacao-refresh.md) | Renovação do OAuth do MCP tolera a reapresentação do refresh por 60 s: um par novo substitui o sucessor, uma só cadeia viva; fora da janela ou com o sucessor já trocado, revoga a conexão (issue #465); essa revogação foi revista pela ADR 0064 | Proposta | 2026-12-07 |
| [0062](0062-padrao-de-movimento-canonico.md) | Movimento do exercício padronizado: `exercise_catalog.movement` guarda um de 20 rótulos do dono `domain/movement_patterns.py`, sem coluna nova; migração 136 reescreve o catálogo (issue #460) | Proposta | 2026-12-07 |
| [0063](0063-cadastro-exercicios-via-mcp.md) | Cadastro e manutenção de exercícios do catálogo via MCP: rotas novas com transação e prévia `dry_run` sem escrita, MCP fino com schema do modelo da rota, prévia só com token write, duplicação aditiva sobre a rota da #467, domínio `treino` (issue #453) | Proposta | 2026-12-08 |
| [0064](0064-mcp-oauth-tolerancia-access-e-reuso-sem-revogar.md) | OAuth do MCP: access aceito até 120 s depois de vencer (não revogado, conexão utilizável), 401 do `/mcp` com `error="invalid_token"` (omitido sem token), substituição na janela sem revogar access e reapresentação de refresh fora da janela ou bifurcada só recusa, sem revogar a conexão; revê a decisão 3 e a revogação de access da decisão 1 da ADR 0061 | Proposta | 2026-12-08 |
| [0065](0065-semana-da-rotacao-escolhida-na-geracao.md) | Semana da rotação das alternativas escolhida na geração da ficha: campo opcional `rotation_week` em `POST /workout-plans/generate`, rota `GET /workout-plan-templates/{id}/rotation-weeks` com a semana padrão do gerador e o ciclo (mmc das opções), auditoria `generation_audit.rotation` `{week, monday, source}` (depois `{week, cycle, source}`); base da rotação inalterada (issue #483); a parte da semana foi substituída pela 0070 | Proposta; parte da semana do calendário: Substituída por [0070](0070-rotacao-por-ciclo.md) | 2026-12-08 |
| [0066](0066-taco-na-zero-oleos-sais.md) | `NA` da TACO vale 0 nos óleos, azeites e sais (migração 137: proteína, carboidrato, fibra e sódio de 259, 260, 267–272; energia, proteína, carboidrato, gordura total e fibra de 516 e 517), sem proveniência por campo; diário e versões de receita gravados não mudam | Proposta | 2026-12-08 |
| [0067](0067-mcp-oauth-access-24h-refresh-sem-revogacao-por-reuso.md) | OAuth do MCP: access de 24 h (`expires_in` 86400) e todo refresh válido apresentado, mesmo já trocado e de qualquer idade, gera um par novo sem revogar token nem conexão; substitui a janela de 60 s e a cadeia única das ADRs 0061 e 0064 | Proposta | 2026-12-09 |
| [0068](0068-receita-nutriente-ausente-conta-zero.md) | Receita: nutriente ausente no ingrediente conta 0 (total e por 100 g para todos os campos); `incomplete_fields` e `missing_by_field` vazios, sem `recipe_incomplete`; diário inalterado; substitui o item 5 da ADR 0035 | Proposta | 2026-12-09 |
| [0069](0069-parametros-por-opcao-na-rotacao.md) | Parâmetros próprios de cada opção da rotação (séries, RPE, descanso, medida e janela; reps seguem da progressão); campo ausente herda do item; dono `api/app/generation/alternative_rotation.py`; editor das opções 2 e 3, espelho gerado com fixture de paridade e preservação na reordenação; sem migração | Aceita | 2026-12-12 |
| [0070](0070-rotacao-por-ciclo.md) | Rotação das alternativas por ciclo (sequência dos dias do Modelo, lida do histórico de fichas), e não pela semana do calendário; substitui a parte da semana das ADRs 0039 e 0065 (issue #510) | Aceita | 2026-12-13 |
| [0071](0071-motor-de-forca-fronteira.md) | Motor de força, fronteira e armazenamento (entrega 1 da #508): `training_engine` por Modelo (`standard` | `strength_v1`, dono `api/app/domain/strength/`), `set_plan_json` com limites nomeados, regra `set_plan_allowed` e bloqueio de cliente antigo (409), convivência com `training_goal=strength` do M97, 422 de meio-estado em `_dispatch_plan_generation`, golden de hipertrofia e migração 138 aditiva (aplicada antes do backend, `RUN_DB_MIGRATIONS=false`) | Proposta | 2026-12-13 |
| [0072](0072-mcp-escrita-por-secao.md) | Escrita do MCP marcada por seção (token pessoal e conexão OAuth); a leitura continua por domínio (issue #526) | Proposta | 2026-12-14 |
| [0073](0073-nutricao-detalhe-adaptativo-e-curvas.md) | Detalhe do gasto adaptativo e curvas da projeção (plano × ritmo real), sem alterar meta, plano nem gasto gravados (issue #538) | Proposta | 2026-12-16 |
| [0074](0074-checkin-semanal-dias-de-todos-os-planos.md) | Check-in semanal conta os dias dos dois planos quando o plano muda na semana; a proposta ajusta o plano vigente (issue #541) | Aceita | 2026-12-16 |
| 0075 | Não usado: número reservado para a v6, abandonada em 17/12 sem ADR (ver [0076](0076-adaptive-v5-sem-ancora-da-formula.md)) | — | 2026-12-17 |
| [0076](0076-adaptive-v5-sem-ancora-da-formula.md) | Mistura da base do adaptativo sem âncora na fórmula: `mix_weight` sai de 0 só com evidência, sobe até 1 e não recua; incerteza que cresce em suspensão; `adaptive-v5.1` (issue #547) | Aceita | 2026-12-17 |
| [0077](0077-incerteza-com-consequencia-na-meta.md) | Contexto da pesagem (WLS com fator de variância), incerteza com salto de kcal/kg e faixa do balanço real na meta, sem aviso: `adaptive-v5.2`; v6 abandonada, com o limite estatístico registrado (issue #547) | Aceita | 2026-12-17 |
| [0078](0078-ciclo-pelo-tempo-planejado.md) | Proposta de ciclo de carbo pelo botão "puxar do Modelo" com o tempo planejado por dia: desvio de 10% da média dos 7 dias, sem gravação e sem mudar meta (issue #552) | Aceita | 2026-12-17 |
| [0079](0079-progressao-do-motor-de-forca.md) | Progressão do motor de força: carga da âncora pelo e1RM da top set (RPE × reps), recalculada no início da sessão; sessões de força fora da progressão de hipertrofia; `strength_v1.2` (issue #508, E5a) | Aceita | 2026-12-17 |
| [0080](0080-tema-claro-padrao.md) | Tema claro (fundo cinza neutro) como padrão do app, sem chave de prévia; o escuro é opção do usuário no Perfil, salva no aparelho (issue #559, fase 2.8) | Aceita | 2026-12-18 |
| [0081](0081-cluster-e-ondas-motor-de-forca.md) | Cluster por série (`cluster` no `set_plan`, uma linha com as reps totais, 1 série de trabalho) e onda 3/2/1 como estrutura pronta `wave_321` no motor de força; corrige a premissa da ADR 0071 sobre "técnica por série" (issue #508, E6) | Aceita | 2026-12-18 |
| [0082](0082-fator-de-atividade-informado.md) | Fator de atividade informado como número no plano alimentar (1,00 a 2,50, passo 0,01; coluna `nutrition_plans.activity_factor`, migração 143): substitui o fator da escala nos modos TMB × fator, fora do adaptativo; sem ele, resultado idêntico (issue #587) | Aceita | 2026-12-18 |
| [0083](0083-ingestao-de-passos.md) | Ingestão de passos diários (#590): tabela `daily_steps` por (usuário, dia, fonte) com o maior valor do dia (migração 144); token `mfs_` próprio, só hash guardado, que só autentica `POST /ingest/steps`; leitura com média de 7 dias dos dias registrados (ausência não é 0) no dono `domain/steps.py`; MCP `passos` e `registrar_passos` | Aceita | 2026-12-19 |
| [0084](0084-modo-neat-plano-nutricional.md) | Modo NEAT por passos no plano alimentar: gasto = TMB + passos × kcal/passo (padrão 0,5 × peso × 0,415 × altura, ajustável em `nutrition_plans.kcal_per_step`, migração 145) + força + cardio sem passos; média de 7 dias sem passos no dia; sem registro não publica (issue #591, fase 1) | Proposta | 2026-12-19 |
| [0085](0085-equilibrio-semanal-plano-nutricional.md) | Equilíbrio semanal do plano alimentar (#598): a meta da semana (soma dos alvos diários) é distribuída por `alvo médio + 0,5 × (gasto do dia − gasto médio)`, com piso (padrão TMB) e teto opcional redistribuídos e dias passados congelados; chave por plano `weekly_balance` (migração 146), ligada só em rascunho novo; dono `nutrition/weekly_balance.py`. |
| [0086](0086-fala-modo-treino-elevenlabs.md) | Fala do Modo Treino via ElevenLabs (issue #626) | Aceita | 2026-12-21 |
| [0087](0087-gasto-de-forca-por-densidade-no-neat.md) | Gasto de força por densidade no modo NEAT: MET pela densidade da sessão, kcal do relógio como referência (issue #643, E1) | Aceita | 2026-12-23 |
| [0088](0088-divergencia-gasto-estimado-implicito.md) | Divergência entre gasto estimado e gasto implícito em 14 e 28 dias, com margem de 95% e snapshot no check-in semanal, só leitura (issue #643, E2a) | Aceita | 2026-12-23 |
| [0089](0089-rotina-diaria-fechamento-e-checkin.md) | Rotina diária às 00:01 de São Paulo que sincroniza, fecha o dia anterior, recalcula metas e gera o check-in sem abrir o app, com origem do fechamento (`auto`) na migração 149 (issue #643, E2b) | Aceita | 2026-12-23 |
| [0090](0090-refeed-sem-previsao-historica.md) | Refeed e pausa sem previsão pelo histórico: em dia de fase de manutenção, sem previsão pelo histórico, sem treino previsto do Modelo e sem cardio previsto; a sessão programada (ficha do dia) soma enquanto o treino está por vir (issue #673) | Aceita | 2026-12-25 |
| [0091](0091-partida-da-api.md) | Partida da API com inicialização assíncrona do Lambda Web Adapter e `.pyc` unchecked-hash nas imagens da `api-core` e da `engines`, sem custo (issue #688, opção A) | Aceita | 2026-12-27 |

Documentação operacional da frente mobile: [docs/mobile/README.md](../mobile/README.md). Plano e status: [docs/mobile/MOBILE_IMPLEMENTATION_PLAN.md](../mobile/MOBILE_IMPLEMENTATION_PLAN.md).
