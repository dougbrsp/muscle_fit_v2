import { afterEach, describe, expect, it, vi } from 'vitest';

import { apiFetch } from './api';

// #732: prova da trava de `vitest.setup.ts`.

const registro = () => (globalThis as { chamadasDeRedeBloqueadas?: string[] }).chamadasDeRedeBloqueadas!;
const URL_TESTE = 'http://api.test.invalid/x';
const MENSAGEM = `Rede bloqueada nos testes: POST ${URL_TESTE}. Simule a chamada.`;

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('rede bloqueada nos testes', () => {
  it('a base da API é um domínio reservado', () => {
    expect(process.env.NEXT_PUBLIC_API_BASE_URL).toBe('http://api.test.invalid');
  });

  it('rejeita com método e URL', async () => {
    await expect(fetch(URL_TESTE, { method: 'post' })).rejects.toThrow(MENSAGEM);
    expect(registro().splice(0)).toEqual([MENSAGEM]); // esvazia: esta chamada é esperada
  });

  it('apiFetch sem simulação não sai para a rede', async () => {
    await expect(apiFetch('/auth/me')).rejects.toThrow();
    // `apiFetch` repete o GET que falha: cada tentativa é registrada.
    expect(new Set(registro().splice(0))).toEqual(new Set(['Rede bloqueada nos testes: GET http://api.test.invalid/auth/me. Simule a chamada.']));
  });

  // `fails`: o teste só passa porque o `afterEach` da trava o reprova, mesmo com o erro engolido.
  it.fails('reprova o teste que engole o erro', async () => {
    await fetch(URL_TESTE).catch(() => {});
  });

  it('simulação passa e a trava volta depois', async () => {
    const trava = globalThis.fetch;
    vi.stubGlobal('fetch', async () => new Response('ok'));
    expect(await (await fetch(URL_TESTE)).text()).toBe('ok');
    vi.unstubAllGlobals();
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('spy'));
    expect(await (await fetch(URL_TESTE)).text()).toBe('spy');
    vi.restoreAllMocks();
    expect(globalThis.fetch).toBe(trava);
    expect(registro()).toEqual([]);
  });
});
