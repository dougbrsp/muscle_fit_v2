# Operação do /ship

Execute da raiz do checkout com Claude Code 2.1.319+, Git e Python 3.11+. Para o gate de aplicativo, prepare as dependências locais já usadas pelo MuscleFit. Consulte o README da entrega para instalação e rollback.

```powershell
python .claude/scripts/lead.py
```

Dentro da sessão use `/ship plano <objetivo>`, `/ship <objetivo>` ou `/ship retomar`. Um objetivo expresso como pedido de plano fica em leitura. O lead decide a arquitetura e usa o grafo para o trabalho autorizado. Solicite explicitamente a abertura do PR se ela fizer parte da entrega.

```mermaid
flowchart TD
  P[Plano e riscos] --> G{Decisão do usuário?}
  G -- Sim --> H[Aguardar decisão registrada]
  H --> D
  G -- Não --> D[Executar tarefas prontas na ordem do grafo]
  D --> R[Congelar diff e revisar em paralelo]
  R -- Aprovado --> V[Verificação local dirigida]
  R -- Achados --> L{Limite de correção}
  V -- Falhou --> L
  L -- Até cinco correções com avanço --> D
  L -- Esgotado ou sem avanço --> B[Bloqueado com evidências]
  V -- Passou --> F[Diff verificado]
  F -- Publicação autorizada --> PR[PR para develop e CI]
```

## Catálogo de agentes

| Papel | Modelo padrão | Quando usar |
|---|---|---|
| `tech-lead` | `best` pelo launcher | Planejamento, dependências, arbitragem e gates |
| `Explore` | `haiku` pedido ao Agent | Busca de arquivos, inventário e leitura delimitada |
| `docs-curator` | `haiku` | Documentar decisões já tomadas |
| Backend, frontend, fullstack, AWS, IA, Zepp e QA | `sonnet` | Implementar, testar e relatar evidências no escopo atribuído |
| Revisores de código, motores, segurança e produção | `sonnet` | Parecer em contexto novo e somente leitura |
| Especialista ou revisor designado | `opus` por chamada | Contrato transversal, risco alto ou dificuldade técnica comprovada |

O limite de turnos de cada agente é o `maxTurns` da definição dele em `.claude/agents/`. O esforço também fica na definição, no campo `effort`; o `tech-lead` não tem o campo e segue o esforço da sessão. O Tech Lead pede `effort: high` na chamada quando a tarefa envolver regra ou semântica de motor, migração ou SQL, autenticação, RBAC ou IAM, hooks e scripts do harness, ou bug sem causa clara. Um retorno parcial não vale como conclusão. Dentro de cada checkout ou worktree, rode uma tarefa de escrita por vez; frentes independentes rodam em paralelo, uma execução do /ship por worktree, cada uma com o próprio estado e o próprio `ship-input`; no máximo três revisores em paralelo por execução. QA escreve só testes atribuídos e o revisor de código examina também esse diff. Se a configuração da organização substituir um modelo ou o alias herdar a versão da família da sessão, veja o modelo em `/tasks`. Preço efetivo e limite de uso dependem do provedor e do plano.

**Chrome.** Os limites de uso do Claude in Chrome estão em `.claude/agents/tech-lead.md`. O acesso vale em sessão nova, com o Chrome ligado (`/chrome` ou `claude --chrome`) e a extensão conectada; pelo `lead.py`, a opção `--strict-mcp-config` não impede o Chrome (medido com `--chrome`). A barreira técnica é a permissão por site na extensão: libere só o que for usar.

## Contrato dos dados

Mantenha entradas JSON em `.claude/local-state/ship-input/`. O diretório `ship/` guarda estado, logs, recibos e diff congelado. Ambos ficam fora dos commits. Sempre execute o script a partir da raiz do checkout. Os exemplos abaixo são estruturais.

```json
{
  "goal": "Documentar contrato e exemplo",
  "risks": [],
  "tasks": [
    {
      "id": "contrato",
      "agent": "docs-curator",
      "files": ["docs/contrato.md"],
      "deps": [],
      "acceptance": "Descrever a fonte do comportamento e os limites."
    },
    {
      "id": "exemplo",
      "agent": "docs-curator",
      "files": ["docs/exemplo.md"],
      "deps": ["contrato"],
      "acceptance": "Validar um exemplo pelo contrato."
    }
  ]
}
```

Valores de `risks`: `motores`, `producao` e `seguranca`. O grafo acrescenta revisores por caminhos de risco conhecidos. Classifique também mudanças semânticas que apareçam em consumidores, telas e prompts. Cada caminho exato pertence a uma tarefa. Caminhos são exatos e literais: colchetes de rotas dinâmicas (`app/[id]/page.tsx`) são permitidos; curingas (`*`, `?`) não, e o git os recebe com `GIT_LITERAL_PATHSPECS=1`. Em renomeação, inclua caminho antigo e novo. Atribua alterações de submódulo pelo caminho do gitlink e valide o trabalho no repositório do submódulo. O autor deixa o submódulo numa branch de trabalho própria, sem commitar (o `report` recusa HEAD destacado e `main`, `master` ou `develop`), e o `report` faz o commit local dos submódulos sujos da tarefa, sem hooks do git, com a mensagem de `submodule_commit_message` do resultado ou uma padrão com o ID do run e da tarefa. O `report` só commita submódulo já registrado (gitlink) na base do run e recusa qualquer outro caminho com `.git`; o commit leva tudo que não estiver no `.gitignore` do submódulo (`git add -A`), então o autor deixa nele só o que deve ser publicado. O `report` também confere que o gitdir é exatamente `modules/<nome>` do repositório principal (sem `commondir` e com `core.worktree` apontando para o caminho) e que o commit não alterou refs do principal; em worktree linkado ou submódulo com repositório embutido (`.git` diretório) ele recusa o commit, pois não é suportado. O push da branch do submódulo acontece na publicação.

Opcionalmente inclua `gate` no plano ou registre depois com `gate <arquivo>`. A escolha registrada deve ser repassada às tarefas afetadas.

```json
{
  "question": "Qual comportamento queremos diante de evidência ambígua?",
  "impact": "Afeta a classificação mostrada ao usuário.",
  "recommendation": "estavel",
  "options": {"estavel": "Manter estável", "insuficiente": "Exibir evidência insuficiente"}
}
```

O Tech Lead apresenta `confirmations.gate` com o formulário nativo `AskUserQuestion`. Selecione e envie uma opção na própria conversa. O hook associa a resposta à sessão, à chamada e ao gate pendente. A execução continua quando o checkpoint registrar a escolha. Cancelar o formulário, responder em texto livre ou deixar a pergunta expirar mantém a decisão pendente. Para encerrar a execução, peça ao Tech Lead e confirme no formulário de encerramento.

| Comando do grafo | O que registra ou confere |
|---|---|
| `start plano.json` | DAG válido, branch e base limpas. Só um run por checkout ou worktree |
| `status` | Estado, tarefas prontas, formulários, decisões, revisores, recibos e evidências |
| `claim ID` e `report ID resultado.json` | Início e fim do autor. Resultado contém `status` (`done` ou `blocked`), `evidence` e, opcional, `submodule_commit_message`; o `report` commita localmente os submódulos sujos da tarefa |
| `review` e `verdict REVISOR parecer.json` | Parecer sobre a revisão congelada. Informe `revision`, `agent_id` observado em recibo, `status` (`pass`, `changes`, `blocked`) e `evidence` |
| `verify testes.json` | Roda o gate local direcionado e registra exit code e log. O manifesto contém `backend_tests` e `frontend_tests`; testes unitários alterados entram automaticamente. Ruff/compilação/typecheck cobrem produção afetada, a guarda global roda uma vez quando algum fonte varrido muda e a suíte do harness fica restrita a scripts, hooks e configuração executáveis |
| `rework ID [ID ...]` | Reabre apenas os autores afetados. Revisa e verifica o diff inteiro novamente |
| `ready` | Compara a versão pronta com a revisão aprovada e validada |
| `archive` | Arquiva um estado terminal após a conclusão ou o encerramento confirmado, preservando os arquivos |

Todos os comandos usam o prefixo `python .claude/scripts/ship.py`. Use status após interrupção e procure um autor ainda ativo em `/tasks`. Se `origin/develop` mudar, preserve o diff, encerre a execução e monte um novo plano após integrar a base. Com a base ou a branch mudada (identidade divergente), `status`, `archive` e `cancel` continuam funcionando e, dos demais comandos, o grafo aceita só o `report` da tarefa ativa com `status` `blocked`, evidência preenchida e a execução na fase de execução. Ele leva a execução à fase `blocked` sem commit nem conferência de escopo, registra no histórico e na razão que a base mudou e libera o `archive`. Sem tarefa ativa, use o formulário de encerramento e arquive. Orientação operacional (o hook não a impõe): atualizar `origin/develop` (`git fetch` ou `git pull`, em qualquer worktree) com tarefa ativa em outro escopo faz a identidade dela divergir. Por isso, crie worktrees novos a partir de `origin/develop` atualizada ANTES de reivindicar tarefas, ou enquanto as execuções ativas não tiverem tarefa reivindicada. Se precisar atualizar com tarefa ativa em outro escopo, registre essa tarefa como bloqueada e replaneje. Se a máquina cair deixando a pasta `lock`, confirme que nenhum processo do grafo está ativo antes de removê-la. O checkpoint também guarda decisões humanas. Para conhecimento durável, use ADRs e o mapa de motores, sem transferir automaticamente transcrições para memória compartilhada.

**Execuções em paralelo.** Cada frente independente tem o próprio worktree, criado a partir de `origin/develop` com `git fetch origin` e `git worktree add <caminho> -b <branch> origin/develop`, ou com o isolamento de worktree do agente seguido de `git checkout -B <branch> origin/develop`. Nele, o Tech Lead roda `python .claude/scripts/ship.py <comando>` com o diretório do worktree como raiz (`cd <worktree> && python .claude/scripts/ship.py status`), publica com `git -C <worktree> …` ou `cd <worktree> && …` com caminho literal e inclui a `revision` no briefing de cada revisor. Os formulários de gate e de encerramento continuam na sessão principal e valem também para a execução de worktree registrado: o hook acha a execução pelo formulário (que traz o ID) em qualquer escopo registrado, confere a pergunta e as opções contra o `status` daquele escopo e grava a escolha no estado dele. A conversa pode estar no checkout principal ou no worktree dono da execução. Continuam negados o ID que não existe em nenhum escopo, o formulário alterado, o subagente e a pasta que não é worktree registrado. Rode `npm ci` no worktree, sem junção para o `node_modules` de outro checkout. O grafo do Graphify só existe no checkout principal. Conflitos prováveis entre frentes: `docs/motores/FONTES_DA_VERDADE.md`, `api/tests/unit/test_guarda_fontes_da_verdade.py` e o espelho gerado `frontend/src/lib/motor-constants.generated.json`. O espelho nunca se resolve à mão: depois do merge, regrave-o com `cd api && python tests/unit/test_m76_lote1b_espelhos_fe.py --gravar`. Uma execução que altere algum `*.py` de `.claude/scripts/` roda no checkout principal (item 7 abaixo).

Os hooks julgam cada comando e cada edição pelo escopo a que pertencem. Escopo é o checkout principal ou um worktree registrado dele, com estado em `.claude/local-state/ship`; uma execução está ativa enquanto o `state.json` desse escopo existir. As regras estão em `.claude/hooks/guarda_fluxo.py` (`avaliar_comando`, `avaliar_edicao`) e `.claude/hooks/escopo.py` (`escopos`, `estado`).

1. Destino do comando. `cd <worktree> && …` no início da linha e `git -C <worktree> …` valem para aquele worktree, com caminho literal em `C:\…`, `C:/…` ou `/c/…` (Git Bash). `cd <dir>; …` não troca o escopo: o destino entra como base possível ao lado da atual, e o comando vale para as execuções de todos os destinos possíveis. Destino com variável, curinga ou fora do checkout principal e dos worktrees registrados, e linha que cite variável de repositório do git (`GIT_DIR`, `GIT_WORK_TREE` e afins), valem para todas as execuções ativas nas publicações. A busca por essas variáveis olha o comando: o corpo de heredoc fica fora dela, e o valor de `-m`, `--title` e `--body` fica fora nos segmentos de `git` e `gh`.
2. Push. Só a forma `git push [-u | -q | -v] <remoto> <branch em checkout naquele escopo>` é julgada pelo próprio escopo; redirecionamentos de saída no fim da linha (`2>&1`, `> arquivo`) não contam para essa forma. Qualquer outra forma (sem refspec, outra branch, `HEAD`, refspec com `:`, curinga, `--no-verify`) vale para todas as execuções ativas, que precisam estar verificadas. A recusa de `--force`, `-f`, `--force-with-lease`, `--mirror`, `--all`, `--tags`, de refspec com `+` e de push para `main`, `master` ou `develop` vale com qualquer execução ativa em qualquer escopo, não só quando a linha alcança uma execução.
3. Commit e `gh pr create`. Um `git commit` ou `gh pr create` é julgado pelo escopo do diretório de destino quando o destino é literal e único, o `gh pr create` não tem `--repo` nem `-R` e o `--head` está ausente ou é a branch desse escopo; caso contrário, vale para todas as execuções ativas. `-c` ou `--config-env` antes do subcomando em `git commit` ou `git push` torna o destino incerto e vale para todas as execuções ativas. Além do diretório, contam as execuções cuja branch é citada na linha ou é a que está em checkout no diretório de destino. Subagente não faz commit, push nem `gh pr create` enquanto houver execução ativa em qualquer escopo: a linha é recusada com "Somente o Tech Lead publica".
4. `gh`. Com execução ativa, `gh api`, `gh workflow` e `gh alias` ficam bloqueados para todos. `gh pr merge` é do Tech Lead, nunca com `--admin` nem por subagente, e é recusado quando alcança uma execução ativa: ele é julgado pelo diretório de onde parte, pelas branches citadas na linha e pela branch em checkout nesse diretório. O número do PR não é mapeado para a branch: cabe ao Tech Lead conferir que o PR não é de execução ativa. Para mesclar uma frente concluída enquanto outra roda, arquive a execução da frente (o `archive` só roda nas fases `blocked`, `verified` ou `cancelled`) e rode `gh pr merge <n>` a partir de um checkout ou worktree sem execução ativa, sem citar na linha a branch de execução ativa.
5. Configuração e aliases do git. Com execução ativa, são negados: `git config` de escrita com chave de publicação ou de repositório (`remote.*.push`, `remote.*.pushurl`, `remote.*.mirror`, `push.*`, `core.worktree`, `core.hooksPath`, `core.bare`, `url.*.insteadOf`, `alias.*`, `include`, `gitdir`), `git config -e` e qualquer linha com `git` que cite `alias.`. Leituras como `git config --get …` e `--list` passam, salvo quando a linha cita `alias.`. A busca por `alias.` segue a regra do item 1 quanto a heredoc e mensagens.
6. Plano de controle. Sem exceção, as ferramentas de edição não gravam em `.claude/local-state/ship/` de nenhum escopo, que é escrito só pelo `ship.py`, nem em `.git/` do principal e dos worktrees quando há execução ativa. Com execução ativa, também não gravam em `.claude/hooks/`, `.claude/scripts/`, `.claude/agents/`, `.claude/skills/`, `.claude/harness/`, `.claude/settings*.json`, `.claude/CLAUDE.md`, `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md` ou `.mcp.json` do checkout principal, exceto para o subagente cuja tarefa ativa no principal lista o arquivo. Com execução ativa em qualquer escopo, subagente não edita fora dos escopos do repositório; por isso a memória do usuário, que fica fora do repositório, só é gravada pelo `docs-curator` quando não há nenhuma execução ativa em nenhum checkout ou worktree. Um ledger `.claude/local-state/ship` que seja link ou junção para fora do escopo nega as edições com caminho de arquivo, com ou sem execução, até o link ser desfeito. Com execução ativa no escopo do arquivo, subagente só edita o caminho listado na tarefa ativa dele. O Tech Lead, sem `agent_id`, escreve só em `.claude/local-state/ship-input/` de qualquer escopo. Revisor não escreve.
7. Script do grafo. Comando que cita `ship.py` é recusado quando o caminho do `ship.py` que ele executa é variável ou curinga, quando um `cd` da linha não é literal, ou quando o `ship.py` do escopo diverge do do checkout principal. A comparação é de TODOS os `*.py` de `.claude/scripts/` do worktree contra os do checkout principal, byte a byte e ignorando CRLF. O script é julgado em qualquer comando que possa executá-lo, inclusive sem execução ativa; comandos de leitura (`git show`, `grep`, `cat`, `wc` e semelhantes) que só citam o caminho não são julgados por essa regra. A conferência da publicação aplica a mesma comparação e não executa script divergente. Para igualar, recrie o worktree a partir da `develop` atual ou faça rebase. Por isso uma execução que altere algum `*.py` de `.claude/scripts/` roda no checkout principal. Só o Tech Lead cita `ship.py` na linha de comando, e na linha dele `decide` e `cancel` também são recusados: a confirmação e o encerramento ficam na conversa.
8. Execução terminada. Arquive a execução ao concluir a frente, ou remova o worktree (o registro em `.git/worktrees/<nome>` sai com ele). Só o `archive`, que move o `state.json` para fora do escopo, tira a execução da contagem. Uma execução não arquivada num worktree esquecido continua ativa, mesmo verificada, e mantém bloqueados `gh api`, `gh workflow` e as publicações de subagentes em todos os escopos.
9. Limites conhecidos. Um worktree cujo registro em `.git/worktrees/<nome>` esteja ilegível ou inválido deixa de ser escopo, e o estado dele não é aplicado pelos hooks; `git worktree repair` ou `git worktree prune` restabelecem o registro. Um worktree cuja branch não é de nenhuma execução ativa publica sem a verificação do /ship, igual ao checkout principal sem execução. `gh pr merge` identifica a execução pela branch em checkout no diretório e pelas branches citadas na linha, não pelo número do PR. Substituição `$(…)` na mesma linha de `cd <worktree> && git commit …` faz o comando valer também para o diretório atual: use `git -C <worktree>` ou passe a mensagem por arquivo ou heredoc. Comandos de shell (Bash e PowerShell) não passam pelas regras de edição, inclusive gravações por redirecionamento. Hooks e settings dentro de um worktree não entram na regra de controle do principal: só a tarefa ativa daquele escopo os permite.
10. Estado corrompido ou inacessível num worktree. O hook de confirmação lê o estado de todos os escopos e falha fechado: um `state.json` ilegível nega também os formulários das outras execuções. Primeiro tente arquivar a execução daquele worktree. Se o grafo não conseguir ler o estado, preserve o diff (commit local na branch do worktree ou `git -C <worktree> diff` salvo fora dele) e remova o worktree pelo shell, seguindo o item 8.
11. Mudanças do harness. Entregue mudanças em `.claude/scripts/` e `.claude/hooks/` quando não houver outra execução em andamento. Os scripts de cada worktree têm de ser idênticos aos do principal (item 7), e uma execução aberta num worktree antigo fica sem poder rodar o grafo até o worktree ser recriado ou rebaseado.

**Manutenção dos hooks.** `.claude/hooks/guarda_fluxo.py` e `.claude/hooks/escopo.py` são os hooks em uso. Qualquer exceção neles nega as edições, porque o `main` converte a falha em bloqueio. Cada mudança deve deixá-los carregáveis: defina cada nome antes de usá-lo e rode os testes de `.claude/hooks/tests/` depois de cada mudança. Import sem erro não basta, pois nome indefinido dentro de função só aparece quando a função roda. Se o hook travar as edições, o conserto exige autorização explícita do usuário. Incidente de 2026-11-29: uma edição usou dois nomes antes de criá-los e todas as edições por ferramenta ficaram negadas até o usuário autorizar a correção.

Gate humano cabe em mudança de comportamento público sem critério decidido, dados ou migração irreversível, custo relevante, exposição externa ou risco de produção. Uma preferência reversível de implementação cabe ao lead. A publicação do /ship é PR para `develop`. A promoção segue o comando manual preservado e a autorização específica da política do projeto.

Os hooks são proteções operacionais dentro do Claude Code. A conta local, scripts arbitrários e permissões de outros canais continuam com seus próprios poderes. O recibo atesta que houve conclusão observada de um revisor nativo no estágio, e o lead ainda precisa registrar fielmente o parecer. Se faltar recibo, verifique `/hooks`, a confiança no checkout e a versão, e rode novamente o revisor necessário. Preserve a proteção de branches e o CI no GitHub.
