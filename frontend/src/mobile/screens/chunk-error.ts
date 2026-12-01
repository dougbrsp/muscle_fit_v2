/**
 * Falha de download de chunk (rede, rota nunca visitada offline) ou de
 * `import()` dinamico: so isso vira "Sem conexao". Qualquer outro erro de
 * render deve subir para o `ScreenErrorBoundary` do shell.
 */
const CHUNK_MESSAGE =
  /loading (css )?chunk|dynamically imported module|importing a module script failed|failed to fetch dynamically/i;

export function isChunkLoadError(error: unknown): boolean {
  if (!error || typeof error !== 'object') return false;
  const { name, message } = error as { name?: unknown; message?: unknown };
  if (name === 'ChunkLoadError') return true;
  return typeof message === 'string' && CHUNK_MESSAGE.test(message);
}

/** Prazo em que um segundo erro de chunk NAO recarrega de novo (evita laço de reload). */
export const CHUNK_RELOAD_WINDOW_MS = 60_000;
export const CHUNK_RELOAD_KEY = 'mf:chunk-reload-at';

/**
 * Deploy novo apaga os chunks antigos e o CloudFront devolve index.html no lugar:
 * so uma recarga completa pega o HTML atual. Recarrega UMA vez por prazo; offline,
 * erro que nao e de chunk ou `sessionStorage` indisponivel nao recarregam.
 * Nao toca sessao, token nem dados locais. Retorna true se disparou a recarga.
 */
export function reloadOnceOnChunkError(error: unknown, now: number = Date.now()): boolean {
  if (typeof window === 'undefined' || !isChunkLoadError(error)) return false;
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return false;
  try {
    const last = Number(window.sessionStorage.getItem(CHUNK_RELOAD_KEY));
    if (Number.isFinite(last) && last > 0 && now - last < CHUNK_RELOAD_WINDOW_MS) return false;
    window.sessionStorage.setItem(CHUNK_RELOAD_KEY, String(now));
  } catch {
    return false;
  }
  window.location.reload();
  return true;
}
