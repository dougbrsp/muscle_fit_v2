# ADR 0086 - Fala do Modo Treino via ElevenLabs

Status: aceita (21/12/2026). Issue #626.

## Contexto

A análise da série e o resumo do exercício do Modo Treino saem da IA assíncrona (Lambda `workout-ai`, job no DynamoDB) e só aparecem como texto. Durante o treino, o usuário quer ouvir a resposta sem olhar a tela.

## Decisão

- **API HTTP, não MCP.** A api-core chama `POST https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_64` com `xi-api-key` e `model_id`. O MCP da ElevenLabs serve a um agente conversacional, não a um backend: exigiria um cliente MCP no servidor, sem ganho sobre uma chamada HTTP de transporte simples e auditável (`app/elevenlabs_client.py`, `urllib`, timeout de 8 s, sem redirect, sem dependência nova).
- **Voz e modelo:** voz `RGymW84CSmfVugnA5tvA`, modelo `eleven_flash_v2_5` (decisão do mantenedor). Chave única do sistema no secret `musclefit/elevenlabs-api-key`, hidratada em `ELEVENLABS_API_KEY` por `secrets_bootstrap` só na api-core.
- **Troca de voz (22/12):** troca de voz em 22/12 a pedido do mantenedor; como a chave do cache inclui a voz, áudios antigos não são reaproveitados e expiram pelo lifecycle de 30 dias.
- **Texto só do servidor.** `POST /workout-mode/speech {job_id}` lê o job do próprio usuário (`async_jobs.get_job(..., owner_user_id=)`): campo `note` do `workout-ai-evaluate-set` ou `summary` do `workout-ai-exercise-summary`, já concluído. O corpo não aceita texto (`extra="forbid"`). Job de outro usuário ou inexistente: 404; não concluído: 409; tipo sem fala: 422.
- **Cache por conteúdo.** Chave `workout-speech/<sha256(texto normalizado, voz, modelo, formato)>.mp3` no bucket `musclefit-uploads`. Existe (`head_object`): só assina a URL. Não existe: sintetiza, grava com `audio/mpeg` e assina. URL pré-assinada de 10 min (`SPEECH_URL_EXPIRES_SECONDS`); depois disso, "Ouvir de novo" pede a rota de novo e cai no cache, sem crédito. Lifecycle de 30 dias no prefixo. Só resposta `audio/*` não vazia e até 5 MB vira cache.
- **Preferência.** `users.workout_speech_enabled` (migração 148, padrão 0). `GET/PUT /me/workout-speech {enabled}`. Desligada: a rota de fala devolve `{status:"disabled"}` (200) sem ler o job nem chamar a ElevenLabs. Coluna ausente = desligada; PUT responde 503.
- **Tetos** (dono: `app/workout_speech_core.py`): `MAX_CHARS_PER_CALL` 1.500, `USER_DAILY_CHARS` 15.000 e `GLOBAL_DAILY_CHARS` 150.000 por dia UTC. Cache hit não conta; só falha sem cobrança devolve a reserva (ver o fim deste ADR). Contagem em memória por instância da Lambda, como a quota da FatSecret: dispensa migração e escrita por chamada. Limite conhecido: o "global" é por instância e zera no cold start; a proteção dura vem do bloqueio de 1 h ao receber crédito esgotado (402 ou `detail.status` de quota) e do limite da própria conta na ElevenLabs. Se o gasto real passar do previsto, a contagem vai para uma tabela.
- **Falha graciosa.** Chave ausente, teto, erro do provedor (401 chave inválida, 402/quota, 429, 5xx, corpo truncado), S3 ou DynamoDB: `{status:"unavailable", reason}` com 200, nunca 5xx. Orçamento de tempo estourado: `{status:"unavailable", reason:"timeout"}`. O texto segue na tela.
- **Orçamento de tempo único.** Lambda e API Gateway cortam em 29 s. `REQUEST_BUDGET_SECONDS` (22 s, dono `app/workout_speech_core.py`) conta do início do handler e vira um `deadline` monotônico que passa por todas as esperas: a abertura usa `min(HTTP_TIMEOUT_SECONDS, restante) / 2`, porque o timeout do urllib vale por operação e conexão mais espera do cabeçalho somam dois prazos; cada leitura do corpo regrava o timeout do socket com `min(HTTP_TIMEOUT_SECONDS, restante)`; a espera da dedup usa `min(INFLIGHT_WAIT_SECONDS, restante)`; a síntese não começa (nem reserva) com o prazo esgotado. Pior caso: leitura do Aurora e do job, mais `head_object`, consumindo o orçamento até 22 s. O cliente S3 da fala tem conexão 2 s, leitura 4 s e 1 tentativa (`total_max_attempts`), então cada chamada dura no máximo 6 s; todo `head_object` e o `put_object` só começam com folga de 6 s (`deadline - agora >= 2 + 4`), então nenhuma chamada S3 termina depois de 22 s; pior caso < 29 s (sem folga: `unavailable/timeout`; no `put`, sem liberar a reserva; o presign é local, sem rede). Limites fora da garantia: a resolução DNS não tem timeout no urllib e o Aurora frio (resume) nas leituras.
- **Permissão:** `ia.modo_treino/editar` nas três rotas.

## Privacidade

- A chave nunca sai do servidor nem entra em log. Os logs (`elevenlabs.tts_failed`, `workout_speech.ready`, `workout_speech.failed`) levam só tipo de erro, status HTTP, `cache_hit` e número de caracteres, nunca o texto.
- O texto enviado à ElevenLabs é a análise gerada pela IA, sem nome nem identificador do usuário. O áudio fica num prefixo privado, fora da CDN, e só é lido por URL assinada curta. O nome do objeto é um hash e não revela o usuário; o mesmo texto de dois usuários compartilha o objeto.
- O áudio é compartilhado por hash do texto, sem `user_id`: quem obtiver a chave de outro usuário não a encontra por identidade, e o mesmo conteúdo serve a todos.
- O texto da análise vai para um terceiro (ElevenLabs), sujeito à política de retenção e de uso da conta dela.

## Impacto em produção

Nada muda para quem não liga a fala: a coluna nasce 0 para todos, e as rotas de análise e resumo não mudam. Custo novo só com a preferência ligada e em cache miss, limitado pelos tetos.

## Riscos

- **Risco aceito: tetos e bloqueio de crédito em memória.** Os tetos (por usuário e "global") e o bloqueio por crédito esgotado ficam em memória, por instância da Lambda, e zeram no cold start. O gasto máximo real é aproximadamente N instâncias x teto. Proteções efetivas: o limite da conta ElevenLabs (o mantenedor deve configurar teto e alerta de uso), a preferência desligada por padrão e o cache por conteúdo. Gatilho para evoluir: mover o contador para uma tabela com incremento atômico quando houver uso real.
- Erro do `head_object` que não seja 404/NoSuchKey/NotFound (ex.: 403) vira `unavailable/storage_error` sem chamar a ElevenLabs; falha no `put_object` após a síntese NÃO libera a reserva.
- A rota de resumo (`/exercises/{id}/summarize`) exige `ia.analise_treinos`, e a fala exige `ia.modo_treino`: um perfil com só uma das duas vê o texto sem fala, ou o contrário.

## Antes de ligar em produção

Pré-condições, a conferir antes de ligar a fala:

- Configurar teto de gasto e alerta de uso na conta ElevenLabs (o teto diário do app é só a primeira barreira).
- Decisão do mantenedor (21/12): aceita a retenção padrão da ElevenLabs como risco aceito (texto de treino/saúde enviado a terceiro); mitigado por aviso no interruptor e recurso desligado por padrão.
- Registrar que o texto enviado à ElevenLabs é dado de treino e saúde do usuário (anotações e resumos do treino).

Prazo: o relógio de 22 s começa numa dependência declarada antes de `require_permission` e é conferido depois das leituras no Aurora, antes do `put_object` e antes do presign (estouro vira `unavailable/timeout`; o `put` estourado após a síntese não libera a reserva). O Aurora frio (resume) e o DNS ficam fora da garantia dos 29 s. Os clientes S3 da fala têm timeout curto (conexão 2 s, leitura 4 s, 1 tentativa), em cliente próprio; os de `exercise_card_storage` não mudam.

Reserva de créditos: só volta quando a ElevenLabs certamente não cobrou (`UNCHARGED_KINDS` em `app/elevenlabs_client.py`: sem chave, 401 chave inválida, 402/quota, 429, e timeout, DNS ou conexão recusada antes de enviar o request). Não volta em queda de conexão depois do envio (OSError/`RemoteDisconnected` antes do cabeçalho: pode já ter cobrado), timeout durante a leitura do corpo (`timeout_body`), 5xx, corpo truncado (`IncompleteRead`/`HTTPException`), resposta não-áudio, nem em falha ao gravar no S3 depois da síntese, para não permitir ressíntese ilimitada. A síntese simultânea da mesma chave é deduplicada por instância; quem vira dona refaz o `head_object` antes de reservar, e se o áudio já existir vai direto à URL assinada.
