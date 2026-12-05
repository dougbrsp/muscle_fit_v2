import { describe, expect, it } from 'vitest';
import { RESET_CONFIRM_TEXT, isNoReferenceAfterReset, resetAtText } from './progression-reset';

describe('progression-reset', () => {
  it('formata a data do reinício em pt-BR', () => {
    expect(resetAtText('2026-12-03T10:00:00')).toBe('Progressão reiniciada em 03/12/2026');
  });

  it('sem referência só com INSUFFICIENT_DATA e data do reinício', () => {
    expect(isNoReferenceAfterReset('INSUFFICIENT_DATA', '2026-12-03T10:00:00')).toBe(true);
    expect(isNoReferenceAfterReset('INSUFFICIENT_DATA', null)).toBe(false);
    expect(isNoReferenceAfterReset('PROGRESSING', '2026-12-03T10:00:00')).toBe(false);
  });

  it('o texto da confirmação avisa que não dá para desfazer', () => {
    expect(RESET_CONFIRM_TEXT).toContain('Não é possível desfazer');
  });
});
