import { afterAll, afterEach } from 'vitest';

// #732: nenhum teste alcança a rede. O `fetch` sem simulação rejeita e também reprova o teste, porque quem chama
// (React Query) costuma engolir o erro. Instalado uma vez por arquivo de teste: `unstubAllGlobals` volta para ele.
// Função comum (não `vi.fn`), para `restoreAllMocks`/`clearAllMocks` não apagarem a trava nem o registro.
const chamadas: string[] = [];
(globalThis as { chamadasDeRedeBloqueadas?: string[] }).chamadasDeRedeBloqueadas = chamadas;

globalThis.fetch = (input, init) => {
  const request = typeof input === 'object' && 'url' in input ? input : null;
  const url = request ? request.url : String(input);
  const metodo = (init?.method ?? request?.method ?? 'GET').toUpperCase();
  const mensagem = `Rede bloqueada nos testes: ${metodo} ${url}. Simule a chamada.`;
  chamadas.push(mensagem);
  return Promise.reject(new Error(mensagem));
};

// shortcut: chamada disparada por timer depois do teste cai no teste seguinte do mesmo arquivo (a URL identifica);
// a que chega após o último teste cai no `afterAll`.
function cobrar() {
  if (chamadas.length) throw new Error(chamadas.splice(0).join('\n'));
}
afterEach(cobrar);
afterAll(cobrar);
