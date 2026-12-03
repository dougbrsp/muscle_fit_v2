import { describe, expect, it } from 'vitest';
import { canRevokeMcpToken, mcpAccessLabel, mcpConnectionLabel, mcpServerUrl, mcpTokenStatus } from './McpTokensCard';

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

describe('mcpAccessLabel', () => {
  it.each([
    ['write', 'Leitura e escrita'],
    ['read', 'Leitura'],
    ['', 'Leitura'],
    ['admin', 'Leitura'],
  ])('%s -> %s', (access, label) => {
    expect(mcpAccessLabel(access)).toBe(label);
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
