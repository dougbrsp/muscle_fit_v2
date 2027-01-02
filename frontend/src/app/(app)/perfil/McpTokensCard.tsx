'use client';

import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  Code,
  CopyButton,
  Group,
  Loader,
  Modal,
  NumberInput,
  Stack,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { IconAlertTriangle, IconCheck, IconCopy, IconPlugConnected } from '@tabler/icons-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { FormEvent, useState } from 'react';
import { apiFetch, ApiError } from '@/lib/api';
import { getApiBaseUrl } from '@/lib/config';
import { formatDateTimeOrDash } from '@/lib/format';

type McpDomain = 'treino' | 'nutricao' | 'evolucao';

const DOMAIN_OPTIONS: { value: McpDomain; label: string }[] = [
  { value: 'treino', label: 'Treino' },
  { value: 'nutricao', label: 'Nutrição' },
  { value: 'evolucao', label: 'Evolução' },
];

/** Linha de `GET /mcp-tokens`. */
export interface McpTokenItem {
  id: number;
  name: string;
  token_prefix: string;
  domains: string[];
  created_at: string | null;
  last_used_at: string | null;
  expires_at: string | null;
  revoked: boolean;
  expired: boolean;
  access: string;
  write_sections?: string[];
  kind?: 'pessoal' | 'oauth';
  client_name?: string | null;
}

/** Título da conexão; OAuth mostra o app, sem prefixo de token. */
export function mcpConnectionLabel(token: Pick<McpTokenItem, 'name' | 'kind' | 'client_name'>): string {
  return token.kind === 'oauth' ? `${token.client_name || token.name} · via OAuth` : token.name;
}

/** Seção de escrita do catálogo do backend (`write_sections_catalog`). */
export interface WriteSectionMeta {
  id: string;
  label: string;
  domain: string;
}

/** Seções habilitadas: só as dos domínios marcados. */
export function enabledWriteSections(catalog: WriteSectionMeta[], domains: string[]): WriteSectionMeta[] {
  return catalog.filter((section) => domains.includes(section.domain));
}

/** Descarta as seções marcadas cujo domínio foi desmarcado (ou que não estão no catálogo). */
export function pruneWriteSections(sections: string[], catalog: WriteSectionMeta[], domains: string[]): string[] {
  const allowed = new Set(enabledWriteSections(catalog, domains).map((section) => section.id));
  return sections.filter((id) => allowed.has(id));
}

/** Rótulo do acesso do token: seções com escrita, ou "Leitura" se não houver. */
export function mcpAccessLabel(sections: string[] | undefined, catalog: WriteSectionMeta[]): string {
  if (!sections || sections.length === 0) return 'Leitura';
  const labels = sections.map((id) => catalog.find((section) => section.id === id)?.label ?? id);
  return `Escrita: ${labels.join(', ')}`;
}

/** Checkboxes de escrita por seção; sem catálogo (backend antigo) não renderiza nada. */
export function WriteSectionsField({
  catalog,
  domains,
  value,
  onChange,
}: {
  catalog: WriteSectionMeta[];
  domains: string[];
  value: string[];
  onChange: (sections: string[]) => void;
}) {
  if (catalog.length === 0) return null;
  return (
    <Checkbox.Group
      label="Permitir registrar dados (escrita)"
      description="Marque as seções em que o agente poderá registrar e corrigir dados. Ele não apaga registros; pode desassociar equipamento de uma academia, o que dá para desfazer."
      value={value}
      onChange={onChange}
    >
      <Stack gap="xs" mt="xs">
        {catalog.map((section) => (
          <Checkbox
            key={section.id}
            value={section.id}
            label={section.label}
            disabled={!domains.includes(section.domain)}
          />
        ))}
      </Stack>
    </Checkbox.Group>
  );
}

/** Resposta de `POST /mcp-tokens`: o token cru só vem aqui, uma vez. */
interface CreatedMcpToken {
  id: number;
  name: string;
  token: string;
}

const MCP_TOKENS_QUERY_KEY = ['mcp-tokens', 'mine'] as const;
// Espelha MCP_TOKEN_NAME_MAX_LENGTH de api/app/mcp_tokens.py (limite só de entrada; o backend valida).
const MCP_TOKEN_NAME_MAX_LENGTH = 120;

export type McpTokenStatus = 'Revogada' | 'Expirada' | 'Ativa';

/** Status exibido do token; precedência Revogada > Expirada > Ativa. */
export function mcpTokenStatus(token: Pick<McpTokenItem, 'revoked' | 'expired'>): McpTokenStatus {
  return token.revoked ? 'Revogada' : token.expired ? 'Expirada' : 'Ativa';
}

/** Só token ativo pode ser revogado. */
export function canRevokeMcpToken(token: Pick<McpTokenItem, 'revoked' | 'expired'>): boolean {
  return mcpTokenStatus(token) === 'Ativa';
}

const MCP_STATUS_COLOR: Record<McpTokenStatus, string> = { Revogada: 'gray', Expirada: 'yellow', Ativa: 'green' };

/** URL do servidor MCP a partir da base da API, sem barra dupla. */
export function mcpServerUrl(apiBaseUrl: string): string {
  return `${apiBaseUrl.replace(/\/+$/, '')}/mcp`;
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function domainLabel(domain: string): string {
  return DOMAIN_OPTIONS.find((option) => option.value === domain)?.label ?? domain;
}

function CopyField({ value, label }: { value: string; label: string }) {
  return (
    <Stack gap={4}>
      <Text size="sm" fw={600} c="var(--mf-ink)">
        {label}
      </Text>
      <Code block style={{ wordBreak: 'break-all', whiteSpace: 'pre-wrap' }}>
        {value}
      </Code>
      <CopyButton value={value}>
        {({ copied, copy }) => (
          <Button
            variant="light"
            color={copied ? 'green' : 'mf'}
            leftSection={copied ? <IconCheck size={16} /> : <IconCopy size={16} />}
            onClick={copy}
            aria-label={`Copiar ${label.toLowerCase()}`}
          >
            {copied ? 'Copiado' : 'Copiar'}
          </Button>
        )}
      </CopyButton>
    </Stack>
  );
}

/** Seção "Conexões MCP" do perfil (#417): tokens de leitura para agentes de IA. */
export function McpTokensCard() {
  const queryClient = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState('');
  const [domains, setDomains] = useState<string[]>([]);
  const [expiresInDays, setExpiresInDays] = useState<number | string>('');
  const [writeSections, setWriteSections] = useState<string[]>([]);
  const [created, setCreated] = useState<CreatedMcpToken | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<McpTokenItem | null>(null);

  const mcpUrl = mcpServerUrl(getApiBaseUrl());

  const tokensQuery = useQuery({
    queryKey: MCP_TOKENS_QUERY_KEY,
    queryFn: () => apiFetch<{ items: McpTokenItem[]; write_sections_catalog?: WriteSectionMeta[] }>('/mcp-tokens'),
  });

  const createMutation = useMutation({
    mutationFn: (body: { name: string; domains: string[]; write_sections: string[]; expires_in_days?: number }) =>
      apiFetch<CreatedMcpToken>('/mcp-tokens', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: (data) => {
      setCreated(data);
      void queryClient.invalidateQueries({ queryKey: MCP_TOKENS_QUERY_KEY });
    },
  });

  const revokeMutation = useMutation({
    mutationFn: (id: number) => apiFetch(`/mcp-tokens/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      setRevokeTarget(null);
      void queryClient.invalidateQueries({ queryKey: MCP_TOKENS_QUERY_KEY });
    },
  });

  function openCreate() {
    createMutation.reset();
    setCreated(null);
    setName('');
    setDomains([]);
    setExpiresInDays('');
    setWriteSections([]);
    setCreateOpen(true);
  }

  function closeCreate() {
    setCreateOpen(false);
    setName('');
    setDomains([]);
    setExpiresInDays('');
    setWriteSections([]);
    // O token sai da memória da tela ao fechar: não volta a ser exibido.
    setCreated(null);
    // Limpa também o cache de mutations, onde o token cru ficaria em `data`.
    createMutation.reset();
  }

  function handleCreate(event: FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed || domains.length === 0) return;
    const days = typeof expiresInDays === 'number' ? expiresInDays : undefined;
    createMutation.mutate({
      name: trimmed,
      domains,
      write_sections: pruneWriteSections(writeSections, catalog, domains),
      ...(days ? { expires_in_days: days } : {}),
    });
  }

  function openRevoke(token: McpTokenItem) {
    revokeMutation.reset();
    setRevokeTarget(token);
  }

  const items = tokensQuery.data?.items ?? [];
  const catalog = tokensQuery.data?.write_sections_catalog ?? [];

  return (
    <Card withBorder radius="lg" p="lg" style={{ background: 'light-dark(var(--mf-surface), var(--mf-surface-hover))', borderColor: 'var(--mf-hairline)' }}>
      <Stack gap="md">
        <Group justify="space-between">
          <Group gap="xs">
            <IconPlugConnected size={20} color="var(--mf-ink)" />
            <Title order={4} c="var(--mf-ink)">
              Conexões MCP (agentes de IA)
            </Title>
          </Group>
          <Button size="xs" color="mf" onClick={openCreate}>
            Nova conexão
          </Button>
        </Group>
        <Text size="sm" c="var(--mf-ink-2)">
          Tokens para agentes de IA acessarem seus dados. O acesso é de leitura por domínio, e a escrita é opcional, por seção.
        </Text>

        {tokensQuery.isLoading && (
          <Group>
            <Loader size="sm" color="mf" />
            <Text c="var(--mf-ink-2)">Carregando conexões...</Text>
          </Group>
        )}
        {tokensQuery.isError && (
          <Alert color="red" icon={<IconAlertTriangle />} title="Erro ao carregar conexões">
            {errorMessage(tokensQuery.error, 'Não foi possível consultar as conexões MCP.')}
          </Alert>
        )}
        {tokensQuery.data && items.length === 0 && (
          <Text size="sm" c="var(--mf-ink-2)">
            Nenhuma conexão criada.
          </Text>
        )}
        {items.length > 0 && (
          <Stack gap="sm">
            {items.map((token) => (
              <Card key={token.id} withBorder radius="md" p="sm" style={{ borderColor: 'var(--mf-hairline)' }}>
                <Group justify="space-between" align="flex-start" wrap="nowrap">
                  <Stack gap={2} style={{ minWidth: 0 }}>
                    <Group gap="xs">
                      <Text fw={600} c="var(--mf-ink)" truncate>
                        {mcpConnectionLabel(token)}
                      </Text>
                      <Badge size="sm" variant="light" color={MCP_STATUS_COLOR[mcpTokenStatus(token)]}>
                        {mcpTokenStatus(token)}
                      </Badge>
                    </Group>
                    <Text size="xs" c="var(--mf-ink-2)">
                      {token.kind !== 'oauth' && (
                        <>
                          <Code>{token.token_prefix}…</Code> ·{' '}
                        </>
                      )}
                      {token.domains.map(domainLabel).join(', ')} · {mcpAccessLabel(token.write_sections, catalog)}
                    </Text>
                    <Text size="xs" c="var(--mf-ink-2)">
                      Criada em {formatDateTimeOrDash(token.created_at)} · Último uso{' '}
                      {formatDateTimeOrDash(token.last_used_at)}
                    </Text>
                    <Text size="xs" c="var(--mf-ink-2)">
                      Validade: {token.expires_at ? formatDateTimeOrDash(token.expires_at) : 'sem validade'}
                    </Text>
                  </Stack>
                  {canRevokeMcpToken(token) && (
                    <Button size="xs" variant="light" color="red" onClick={() => openRevoke(token)}>
                      Revogar
                    </Button>
                  )}
                </Group>
              </Card>
            ))}
          </Stack>
        )}
      </Stack>

      <Modal opened={createOpen} onClose={closeCreate} title="Nova conexão MCP" size="md">
        {created ? (
          <Stack gap="sm">
            <Alert color="yellow" icon={<IconAlertTriangle />} title="Copie o token agora">
              Este token não será exibido de novo. Se perder, revogue a conexão e crie outra.
            </Alert>
            <CopyField label="Token" value={created.token} />
            <CopyField label="URL do servidor MCP" value={mcpUrl} />
            <Group justify="flex-end">
              <Button color="mf" onClick={closeCreate}>
                Já copiei
              </Button>
            </Group>
          </Stack>
        ) : (
          <form onSubmit={handleCreate}>
            <Stack gap="md">
              <TextInput
                label="Nome da conexão"
                placeholder="ex.: Claude Desktop"
                value={name}
                onChange={(event) => setName(event.currentTarget.value)}
                maxLength={MCP_TOKEN_NAME_MAX_LENGTH}
                required
                data-autofocus
              />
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
              <WriteSectionsField catalog={catalog} domains={domains} value={writeSections} onChange={setWriteSections} />
              <NumberInput
                label="Validade em dias (opcional)"
                description="Vazio = sem validade."
                value={expiresInDays}
                onChange={setExpiresInDays}
                min={1}
                max={3650}
                allowDecimal={false}
                inputMode="numeric"
                allowNegative={false}
              />
              {createMutation.isError && (
                <Alert color="red" icon={<IconAlertTriangle />}>
                  {errorMessage(createMutation.error, 'Não foi possível criar a conexão.')}
                </Alert>
              )}
              <Group justify="flex-end">
                <Button variant="default" onClick={closeCreate}>
                  Cancelar
                </Button>
                <Button
                  type="submit"
                  color="mf"
                  loading={createMutation.isPending}
                  disabled={!name.trim() || domains.length === 0}
                >
                  Gerar token
                </Button>
              </Group>
            </Stack>
          </form>
        )}
      </Modal>

      <Modal opened={revokeTarget !== null} onClose={() => setRevokeTarget(null)} title="Revogar conexão" size="sm">
        <Stack gap="md">
          <Text c="var(--mf-ink)">
            Revogar &quot;{revokeTarget && mcpConnectionLabel(revokeTarget)}&quot;? O agente deixa de acessar seus dados na hora.
          </Text>
          {revokeMutation.isError && (
            <Alert color="red" icon={<IconAlertTriangle size={16} />}>
              {errorMessage(revokeMutation.error, 'Não foi possível revogar a conexão.')}
            </Alert>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setRevokeTarget(null)}>
              Cancelar
            </Button>
            <Button
              color="red"
              loading={revokeMutation.isPending}
              onClick={() => revokeTarget && revokeMutation.mutate(revokeTarget.id)}
            >
              Revogar
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Card>
  );
}
