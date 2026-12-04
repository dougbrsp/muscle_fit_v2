import { describe, expect, it } from 'vitest';
import { ApiError } from '@/lib/api';
import { buildDecisionBody, connectErrorKind, formatRedirectHost, highlightedHost, showWriteOption, verificationLabel } from './ConectarClient';

describe('buildDecisionBody', () => {
  it('permitir com leitura', () => {
    expect(buildDecisionBody(true, ['treino'], false, true)).toEqual({ approve: true, domains: ['treino'], access: 'read' });
  });
  it('escrita só se pedida e marcada', () => {
    expect(buildDecisionBody(true, ['treino'], true, true).access).toBe('write');
    expect(buildDecisionBody(true, ['treino'], true, false).access).toBe('read');
  });
  it('negar não envia domínios nem escrita', () => {
    expect(buildDecisionBody(false, ['treino'], true, true)).toEqual({ approve: false, domains: [], access: 'read' });
  });
});

describe('showWriteOption', () => {
  it('só quando a escrita foi pedida', () => {
    expect(showWriteOption({ write_requested: true })).toBe(true);
    expect(showWriteOption({ write_requested: false })).toBe(false);
    expect(showWriteOption(undefined)).toBe(false);
  });
});

describe('formatRedirectHost', () => {
  it.each([
    ['Claude.AI ', 'claude.ai'],
    ['', 'domínio desconhecido'],
    [null, 'domínio desconhecido'],
  ])('%s -> %s', (host, out) => {
    expect(formatRedirectHost(host)).toBe(out);
  });
});

describe('verificationLabel e highlightedHost', () => {
  const cimd = { verified: true, client_id_host: 'claude.ai', redirect_host: 'cb.example.com' };
  const dcr = { verified: false, client_id_host: null, redirect_host: 'xn--e1afmkfd.xn--p1ai' };
  it('verificado: rótulo com o host do client_id e destaque nele', () => {
    expect(verificationLabel(cimd)).toBe('Domínio verificado: claude.ai');
    expect(highlightedHost(cimd)).toBe('claude.ai');
  });
  it('não verificado: selo e destaque no host de retorno', () => {
    expect(verificationLabel(dcr)).toBe('Não verificado');
    expect(highlightedHost(dcr)).toBe('xn--e1afmkfd.xn--p1ai');
  });
});

describe('connectErrorKind', () => {
  it.each([
    [404, 'invalid'],
    [410, 'invalid'],
    [409, 'limit'],
    [500, 'generic'],
  ])('%s -> %s', (status, kind) => {
    expect(connectErrorKind(new ApiError('x', status))).toBe(kind);
  });
  it('erro não-API é genérico', () => {
    expect(connectErrorKind(new Error('x'))).toBe('generic');
  });
});
