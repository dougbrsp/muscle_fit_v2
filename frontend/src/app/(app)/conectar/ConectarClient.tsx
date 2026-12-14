'use client';

import { Alert, Badge, Button, Card, Checkbox, Group, Loader, Stack, Text, Title } from '@mantine/core';
import { IconAlertTriangle, IconPlugConnected } from '@tabler/icons-react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'next/navigation';
import { useState } from 'react';
import { apiFetch, ApiError } from '@/lib/api';
import { BRAND } from '@/theme';
import { pruneWriteSections, WriteSectionMeta, WriteSectionsField } from '../perfil/McpTokensCard';

type McpDomain = 'treino' | 'nutricao' | 'evolucao';

const DOMAIN_OPTIONS: { value: McpDomain; label: string }[] = [
  { value: 'treino', label: 'Treino' },
  { value: 'nutricao', label: 'Nutrição' },
  { value: 'evolucao', label: 'Evolução' },
];

/** Resposta de `GET /oauth/authorize/requests/{id}`. */
export interface OAuthRequestInfo {
  client_name: string | null;
  client_uri: string | null;
  registration: 'cimd' | 'dcr' | null;
  redirect_host: string | null;
  /** true: cliente CIMD com domínio verificado; false: DCR (autodeclarado). */
  verified: boolean;
  client_id_host: string | null;
  scope: string;
  write_requested: boolean;
  write_sections_catalog?: WriteSectionMeta[];
}

export interface DecisionBody {
  approve: boolean;
  domains: string[];
  write_sections: string[];
}

/** Corpo do POST de decisão; escrita só vale se foi pedida, e só nas seções dos domínios marcados. */
export function buildDecisionBody(
  approve: boolean,
  domains: string[],
  writeSections: string[],
  writeRequested: boolean,
  catalog: WriteSectionMeta[] = [],
): DecisionBody {
  return {
    approve,
    domains: approve ? domains : [],
    write_sections: approve && writeRequested ? pruneWriteSections(writeSections, catalog, domains) : [],
  };
}

export function showWriteOption(info: Pick<OAuthRequestInfo, 'write_requested'> | undefined): boolean {
  return info?.write_requested === true;
}

/** Domínio do redirect para exibição; vazio vira "domínio desconhecido". */
export function formatRedirectHost(host: string | null | undefined): string {
  const trimmed = (host ?? '').trim().toLowerCase();
  return trimmed || 'domínio desconhecido';
}

/** Rótulo de verificação; só o domínio verificado vira identidade. */
export function verificationLabel(info: Pick<OAuthRequestInfo, 'verified' | 'client_id_host'>): string {
  return info.verified ? `Domínio verificado: ${formatRedirectHost(info.client_id_host)}` : 'Não verificado';
}

/** Host em destaque: o do client_id se verificado; senão o de retorno. */
export function highlightedHost(info: Pick<OAuthRequestInfo, 'verified' | 'client_id_host' | 'redirect_host'>): string {
  return formatRedirectHost(info.verified ? info.client_id_host : info.redirect_host);
}

export type ConnectErrorKind = 'invalid' | 'limit' | 'generic';

/** 404/410: pedido inválido ou expirado; 409: teto de conexões. */
export function connectErrorKind(error: unknown): ConnectErrorKind {
  if (!(error instanceof ApiError)) return 'generic';
  if (error.status === 404 || error.status === 410) return 'invalid';
  if (error.status === 409) return 'limit';
  return 'generic';
}

const ERROR_TEXT: Record<ConnectErrorKind, { title: string; body: string }> = {
  invalid: {
    title: 'Pedido inválido ou expirado',
    body: 'Volte ao aplicativo que pediu a conexão e comece de novo.',
  },
  limit: {
    title: 'Limite de conexões atingido',
    body: 'Revogue uma conexão existente em Perfil > Conexões MCP e tente de novo.',
  },
  generic: { title: 'Não foi possível concluir', body: 'Tente novamente em instantes.' },
};

export function ConectarClient() {
  const pedido = useSearchParams().get('pedido');
  const [domains, setDomains] = useState<string[]>(DOMAIN_OPTIONS.map((o) => o.value));
  const [writeSections, setWriteSections] = useState<string[]>([]);

  const infoQuery = useQuery({
    queryKey: ['oauth-request', pedido],
    queryFn: () => apiFetch<OAuthRequestInfo>(`/oauth/authorize/requests/${encodeURIComponent(pedido ?? '')}`),
    enabled: !!pedido,
    retry: false,
  });
  const info = infoQuery.data;
  const catalog = info?.write_sections_catalog ?? [];

  const decide = useMutation({
    mutationFn: (body: DecisionBody) =>
      apiFetch<{ redirect_url: string }>(`/oauth/authorize/requests/${encodeURIComponent(pedido ?? '')}/decisao`, {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    onSuccess: (data) => window.location.assign(data.redirect_url),
  });

  const errorKind: ConnectErrorKind | null = !pedido
    ? 'invalid'
    : infoQuery.isError
      ? connectErrorKind(infoQuery.error)
      : decide.isError
        ? connectErrorKind(decide.error)
        : null;
  const busy = decide.isPending || decide.isSuccess;

  return (
    <Card withBorder radius="lg" p="lg" maw={560} mx="auto" style={{ background: BRAND.bgElevated, borderColor: BRAND.border }}>
      <Stack gap="md">
        <Group gap="xs">
          <IconPlugConnected size={20} color={BRAND.textPrimary} />
          <Title order={3} c={BRAND.textPrimary}>
            Conectar aplicativo
          </Title>
        </Group>

        {pedido && infoQuery.isLoading && (
          <Group>
            <Loader size="sm" color="brand" />
            <Text c={BRAND.textMuted}>Carregando pedido...</Text>
          </Group>
        )}

        {errorKind && (
          <Alert color={errorKind === 'generic' ? 'red' : 'yellow'} icon={<IconAlertTriangle />} title={ERROR_TEXT[errorKind].title}>
            {ERROR_TEXT[errorKind].body}
          </Alert>
        )}

        {info && (
          <>
            <Stack gap={4}>
              {info.verified ? (
                <>
                  <Text fw={700} size="lg" c={BRAND.textPrimary} style={{ wordBreak: 'break-all' }}>
                    {verificationLabel(info)}
                  </Text>
                  <Text size="sm" c={BRAND.textMuted} style={{ wordBreak: 'break-all' }}>
                    Domínio de retorno: {formatRedirectHost(info.redirect_host)}
                  </Text>
                </>
              ) : (
                <>
                  <Badge color="yellow" variant="light" w="fit-content">
                    {verificationLabel(info)}
                  </Badge>
                  <Text size="sm" c={BRAND.textMuted}>
                    {info.client_name || 'Aplicativo sem nome'} (nome informado pelo próprio aplicativo) quer acessar seus dados.
                  </Text>
                  <Text size="sm" c={BRAND.textMuted}>
                    O retorno será para:
                  </Text>
                  <Text fw={700} size="lg" c={BRAND.textPrimary} style={{ wordBreak: 'break-all' }}>
                    {highlightedHost(info)}
                  </Text>
                </>
              )}
              {info.client_uri && (
                <Text size="xs" c={BRAND.textMuted} style={{ wordBreak: 'break-all' }}>
                  Site informado pelo aplicativo: {info.client_uri}
                </Text>
              )}
            </Stack>
            <Alert color="yellow" icon={<IconAlertTriangle />}>
              Só permita se você mesmo iniciou esta conexão agora.
            </Alert>
            <Checkbox.Group
              label="Domínios"
              value={domains}
              onChange={(next) => {
                setDomains(next);
                setWriteSections((current) => pruneWriteSections(current, catalog, next));
              }}
            >
              <Group mt="xs">
                {DOMAIN_OPTIONS.map((option) => (
                  <Checkbox key={option.value} value={option.value} label={option.label} />
                ))}
              </Group>
            </Checkbox.Group>
            {showWriteOption(info) && (
              <WriteSectionsField catalog={catalog} domains={domains} value={writeSections} onChange={setWriteSections} />
            )}
            <Group justify="flex-end">
              <Button
                variant="default"
                disabled={busy}
                onClick={() => decide.mutate(buildDecisionBody(false, domains, writeSections, info.write_requested, catalog))}
              >
                Negar
              </Button>
              <Button
                color="brand"
                loading={busy}
                disabled={domains.length === 0}
                onClick={() => decide.mutate(buildDecisionBody(true, domains, writeSections, info.write_requested, catalog))}
              >
                Permitir
              </Button>
            </Group>
          </>
        )}
      </Stack>
    </Card>
  );
}
