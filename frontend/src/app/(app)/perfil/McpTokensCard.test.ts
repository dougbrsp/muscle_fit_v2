import { describe, expect, it } from 'vitest';
import { canRevokeMcpToken, mcpAccessLabel, mcpServerUrl, mcpTokenStatus } from './McpTokensCard';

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
