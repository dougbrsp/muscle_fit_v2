import { describe, expect, it } from 'vitest';
import {
  canRevokeMcpToken,
  enabledWriteSections,
  mcpAccessLabel,
  mcpConnectionLabel,
  mcpServerUrl,
  mcpTokenStatus,
  pruneWriteSections,
} from './McpTokensCard';

/** Funções puras do cartão de tokens MCP (#417). */

describe('mcpTokenStatus', () => {
  it.each([
    [{ revoked: false, expired: false }, 'Ativa'],
    [{ revoked: false, expired: true }, 'Expirada'],
    [{ revoked: true, expired: false }, 'Revogada'],
    [{ revoked: true, expired: true }, 'Revogada'],
  ] as const)('%j -> %s', (token, status) => {
    expect(mcpTokenStatus(token)).toBe(status);
  });
});

describe('canRevokeMcpToken', () => {
  it.each([
    [{ revoked: false, expired: false }, true],
    [{ revoked: false, expired: true }, false],
    [{ revoked: true, expired: false }, false],
    [{ revoked: true, expired: true }, false],
  ] as const)('%j -> %s', (token, can) => {
    expect(canRevokeMcpToken(token)).toBe(can);
  });
});

const CATALOG = [
  { id: 'treino_ao_vivo', label: 'Treino ao vivo', domain: 'treino' },
  { id: 'exercicios', label: 'Exercícios', domain: 'treino' },
  { id: 'nutricao', label: 'Nutrição', domain: 'nutricao' },
];

describe('mcpAccessLabel', () => {
  it('sem seções é Leitura', () => {
    expect(mcpAccessLabel([], CATALOG)).toBe('Leitura');
    expect(mcpAccessLabel(undefined, CATALOG)).toBe('Leitura');
  });
  it('lista os rótulos das seções com escrita', () => {
    expect(mcpAccessLabel(['treino_ao_vivo', 'nutricao'], CATALOG)).toBe('Escrita: Treino ao vivo, Nutrição');
  });
});

describe('seções de escrita por domínio', () => {
  it('habilita só as seções dos domínios marcados', () => {
    expect(enabledWriteSections(CATALOG, ['nutricao']).map((s) => s.id)).toEqual(['nutricao']);
    expect(enabledWriteSections(CATALOG, [])).toEqual([]);
  });
  it('desmarcar o domínio desmarca as seções dele', () => {
    expect(pruneWriteSections(['treino_ao_vivo', 'nutricao'], CATALOG, ['nutricao'])).toEqual(['nutricao']);
  });
  it('sem catálogo nenhuma escrita é enviada', () => {
    expect(pruneWriteSections(['nutricao'], [], ['nutricao'])).toEqual([]);
  });
});

describe('mcpServerUrl', () => {
  it.each([
    ['https://api.x', 'https://api.x/mcp'],
    ['https://api.x/', 'https://api.x/mcp'],
    ['https://api.x///', 'https://api.x/mcp'],
    ['https://api.x/v1/', 'https://api.x/v1/mcp'],
  ])('%s -> %s', (base, url) => {
    expect(mcpServerUrl(base)).toBe(url);
  });
});

describe('mcpConnectionLabel', () => {
  it('pessoal usa o nome; ausência de kind é pessoal', () => {
    expect(mcpConnectionLabel({ name: 'Meu', kind: 'pessoal', client_name: null })).toBe('Meu');
    expect(mcpConnectionLabel({ name: 'Meu' })).toBe('Meu');
  });
  it('oauth mostra o app e cai no nome sem client_name', () => {
    expect(mcpConnectionLabel({ name: 'x', kind: 'oauth', client_name: 'Claude' })).toBe('Claude · via OAuth');
    expect(mcpConnectionLabel({ name: 'x', kind: 'oauth', client_name: null })).toBe('x · via OAuth');
  });
});
