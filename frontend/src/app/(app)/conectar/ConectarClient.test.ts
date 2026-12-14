import { describe, expect, it } from 'vitest';
import { ApiError } from '@/lib/api';
import { buildDecisionBody, connectErrorKind, formatRedirectHost, highlightedHost, showWriteOption, verificationLabel } from './ConectarClient';

const CATALOG = [
  { id: 'treino_ao_vivo', label: 'Treino ao vivo', domain: 'treino' },
  { id: 'nutricao', label: 'Nutrição', domain: 'nutricao' },
];

describe('buildDecisionBody', () => {
  it('permitir só leitura', () => {
    expect(buildDecisionBody(true, ['treino'], [], true, CATALOG)).toEqual({ approve: true, domains: ['treino'], write_sections: [] });
  });
  it('escrita só se pedida e só nas seções dos domínios marcados', () => {
    expect(buildDecisionBody(true, ['treino'], ['treino_ao_vivo', 'nutricao'], true, CATALOG).write_sections).toEqual(['treino_ao_vivo']);
    expect(buildDecisionBody(true, ['treino'], ['treino_ao_vivo'], false, CATALOG).write_sections).toEqual([]);
  });
  it('negar não envia domínios nem escrita', () => {
    expect(buildDecisionBody(false, ['treino'], ['treino_ao_vivo'], true, CATALOG)).toEqual({ approve: false, domains: [], write_sections: [] });
  });
  it('sem catálogo (backend antigo) não envia escrita', () => {
    expect(buildDecisionBody(true, ['treino'], ['treino_ao_vivo'], true).write_sections).toEqual([]);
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
