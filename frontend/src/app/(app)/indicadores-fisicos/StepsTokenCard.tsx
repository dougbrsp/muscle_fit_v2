'use client';

import { Alert, Badge, Button, Card, Code, CopyButton, Group, Loader, Modal, Stack, Text, Title } from '@mantine/core';
import { IconAlertTriangle, IconCheck, IconCopy, IconKey } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { ApiError } from '@/lib/api';
import { formatDateTimeOrDash } from '@/lib/format';
import {
  createStepsIngestToken,
  fetchStepsIngestTokens,
  revokeStepsIngestToken,
  STEPS_TOKENS_QUERY_KEY,
  stepsIngestUrl,
  type CreatedStepsIngestToken,
  type StepsIngestToken,
} from '@/lib/steps-api';

const CODE_STYLE = { wordBreak: 'break-all', whiteSpace: 'pre-wrap' } as const;

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

/** Exemplo de uso com placeholder: nunca interpola um token real. */
export function stepsCurlExample(url: string): string {
  return [
    `curl -X POST ${url} \\`,
    '  -H "Authorization: Bearer mfs_SEU_TOKEN" \\',
    '  -H "Content-Type: application/json" \\',
    '  -d \'{"date": "AAAA-MM-DD", "steps": 8500, "source": "iphone"}\'',
  ].join('\n');
}

/** Tokens de ingestão de passos (#590): gerar (exibido uma vez), listar e revogar. */
export function StepsTokenCard() {
  const queryClient = useQueryClient();
  const [created, setCreated] = useState<CreatedStepsIngestToken | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<StepsIngestToken | null>(null);
  const url = stepsIngestUrl();

  const tokensQuery = useQuery({ queryKey: STEPS_TOKENS_QUERY_KEY, queryFn: fetchStepsIngestTokens });

  const createMutation = useMutation({
    mutationFn: createStepsIngestToken,
    onSuccess: (data) => {
      setCreated(data);
      void queryClient.invalidateQueries({ queryKey: STEPS_TOKENS_QUERY_KEY });
    },
  });

  const revokeMutation = useMutation({
    mutationFn: revokeStepsIngestToken,
    onSuccess: () => {
      setRevokeTarget(null);
      void queryClient.invalidateQueries({ queryKey: STEPS_TOKENS_QUERY_KEY });
    },
  });

  function hideCreated() {
    // O token sai da memória da tela (e do cache da mutation): não volta a ser exibido.
    setCreated(null);
    createMutation.reset();
  }

  const items = tokensQuery.data?.items ?? [];

  return (
    <Card withBorder radius="lg" p="lg" style={{ background: 'var(--mf-card)', borderColor: 'var(--mf-hairline)' }}>
      <Stack gap="md">
        <Group justify="space-between">
          <Group gap="xs">
            <IconKey size={20} color="var(--mf-ink)" />
            <Title order={4} c="var(--mf-ink)">
              Envio automático (token de ingestão)
            </Title>
          </Group>
          <Button
            size="xs"
            color="mf"
            onClick={() => {
              hideCreated();
              createMutation.mutate();
            }}
            loading={createMutation.isPending}
            disabled={!!created}
          >
            Gerar token
          </Button>
        </Group>
        <Text size="sm" c="var(--mf-ink-2)">
          O token só permite enviar passos. Use-o num Atalho do iPhone (ação &quot;Obter conteúdo de URL&quot;, método POST,
          cabeçalho Authorization) ou em qualquer cliente HTTP, como no exemplo:
        </Text>
        <Code block style={CODE_STYLE}>
          {stepsCurlExample(url)}
        </Code>

        {createMutation.isError && (
          <Alert color="red" icon={<IconAlertTriangle />}>
            {errorMessage(createMutation.error, 'Não foi possível gerar o token.')}
          </Alert>
        )}

        {created && (
          <Alert color="yellow" icon={<IconAlertTriangle />} title="Copie o token agora">
            <Stack gap="xs">
              <Text size="sm">Este token não será exibido de novo. Se perder, revogue-o e gere outro.</Text>
              <Code block style={CODE_STYLE} data-testid="steps-token-raw">
                {created.token}
              </Code>
              <Group gap="xs">
                <CopyButton value={created.token}>
                  {({ copied, copy }) => (
                    <Button
                      size="xs"
                      variant="light"
                      color={copied ? 'green' : 'mf'}
                      leftSection={copied ? <IconCheck size={16} /> : <IconCopy size={16} />}
                      onClick={copy}
                      aria-label="Copiar token"
                    >
                      {copied ? 'Copiado' : 'Copiar'}
                    </Button>
                  )}
                </CopyButton>
                <Button size="xs" color="mf" onClick={hideCreated}>
                  Já copiei
                </Button>
              </Group>
            </Stack>
          </Alert>
        )}

        {tokensQuery.isLoading && (
          <Group>
            <Loader size="sm" color="mf" />
            <Text c="var(--mf-ink-2)">Carregando tokens...</Text>
          </Group>
        )}
        {tokensQuery.isError && (
          <Alert color="red" icon={<IconAlertTriangle />} title="Erro ao carregar tokens">
            {errorMessage(tokensQuery.error, 'Não foi possível consultar os tokens de ingestão.')}
          </Alert>
        )}
        {tokensQuery.data && items.length === 0 && (
          <Text size="sm" c="var(--mf-ink-2)">
            Nenhum token gerado.
          </Text>
        )}
        {items.map((token) => (
          <Card key={token.id} withBorder radius="md" p="sm" style={{ borderColor: 'var(--mf-hairline)' }}>
            <Group justify="space-between" align="flex-start" wrap="nowrap">
              <Stack gap={2} style={{ minWidth: 0 }}>
                <Group gap="xs">
                  <Code>{token.prefix}…</Code>
                  <Badge size="sm" variant="light" color={token.revoked ? 'gray' : 'green'}>
                    {token.revoked ? 'Revogado' : 'Ativo'}
                  </Badge>
                </Group>
                <Text size="xs" c="var(--mf-ink-2)">
                  Criado em {formatDateTimeOrDash(token.created_at)} · Último uso {formatDateTimeOrDash(token.last_used_at)}
                </Text>
              </Stack>
              {!token.revoked && (
                <Button
                  size="xs"
                  variant="light"
                  color="red"
                  onClick={() => {
                    revokeMutation.reset();
                    setRevokeTarget(token);
                  }}
                >
                  Revogar
                </Button>
              )}
            </Group>
          </Card>
        ))}
      </Stack>

      <Modal opened={!!revokeTarget} onClose={() => setRevokeTarget(null)} title="Revogar token" size="sm">
        <Stack gap="md">
          <Text c="var(--mf-ink)">
            Revogar o token <Code>{revokeTarget?.prefix}…</Code>? Quem usa este token deixa de conseguir enviar passos.
          </Text>
          {revokeMutation.isError && (
            <Alert color="red" icon={<IconAlertTriangle />}>
              {errorMessage(revokeMutation.error, 'Não foi possível revogar o token.')}
            </Alert>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setRevokeTarget(null)} disabled={revokeMutation.isPending}>
              Cancelar
            </Button>
            <Button
              color="red"
              loading={revokeMutation.isPending}
              onClick={() => revokeTarget && revokeMutation.mutate(revokeTarget.id)}
            >
              Confirmar revogação
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Card>
  );
}
