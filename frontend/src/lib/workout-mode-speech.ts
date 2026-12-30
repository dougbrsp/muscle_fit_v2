// #626: fala da análise da série e do resumo do exercício no Modo Treino.
// O servidor gera o áudio (ElevenLabs, cache por conteúdo no S3) e devolve uma
// URL assinada curta; aqui só pedimos a URL por `job_id`, guardamos em memória
// e tocamos num `HTMLAudioElement` único por sessão. Nada é chamado com a
// preferência desligada, e qualquer falha (rede, 404/409/422, autoplay
// bloqueado) vira "áudio indisponível" em silêncio: a fala nunca trava o treino.

import { notifications } from '@mantine/notifications';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef } from 'react';
import { apiFetch } from './api';
import { useIaControls } from './screen-permissions';

export type WorkoutSpeechPreference = { enabled: boolean };
export type WorkoutSpeechResponse =
  | { status: 'ready'; url: string; expires_in: number }
  | { status: 'disabled' }
  | { status: 'unavailable'; reason?: string };
export type WorkoutSpeechState = 'idle' | 'loading' | 'unavailable' | 'playing';

export function fetchWorkoutSpeechPreference(): Promise<WorkoutSpeechPreference> {
  return apiFetch<WorkoutSpeechPreference>('/me/workout-speech');
}

export function saveWorkoutSpeechPreference(enabled: boolean): Promise<WorkoutSpeechPreference> {
  return apiFetch<WorkoutSpeechPreference>('/me/workout-speech', { method: 'PUT', body: JSON.stringify({ enabled }) });
}

export function requestWorkoutSpeech(jobId: string): Promise<WorkoutSpeechResponse> {
  return apiFetch<WorkoutSpeechResponse>('/workout-mode/speech', { method: 'POST', body: JSON.stringify({ job_id: jobId }) });
}

// Folga para não tocar uma URL que expira no meio do download.
const URL_EXPIRY_MARGIN_MS = 5000;
// WAV mudo de 0 amostras, tocado no primeiro toque para o iOS liberar o elemento.
// `blob:` criado em runtime: a CSP `media-src` não permite `data:`.
const SILENT_WAV_BYTES = 'UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=';
let silentUrl: string | null = null;
function silentWavUrl(): string {
  silentUrl ??= URL.createObjectURL(new Blob([Uint8Array.from(atob(SILENT_WAV_BYTES), (c) => c.charCodeAt(0))], { type: 'audio/wav' }));
  return silentUrl;
}

type Entry = { url?: string; expiresAt?: number; pending?: Promise<string | null>; unavailable?: boolean };

const entries = new Map<string, Entry>();
const autoplayed = new Set<string>();
const queue: Array<{ jobId: string; url: string }> = [];
const listeners = new Set<() => void>();
let audio: HTMLAudioElement | null = null;
let playingJob: string | null = null;

function notify() {
  listeners.forEach((listener) => listener());
}

export function subscribeWorkoutSpeech(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function workoutSpeechState(jobId: string): WorkoutSpeechState {
  if (playingJob === jobId) return 'playing';
  const entry = entries.get(jobId);
  if (entry?.pending) return 'loading';
  return entry?.unavailable ? 'unavailable' : 'idle';
}

// Sem `playing`/`timeupdate` por este tempo, o recurso em curso é dado como travado.
export const SPEECH_STALL_TIMEOUT_MS = 10_000;
let resourceToken = 0;
let watchdog: ReturnType<typeof setTimeout> | null = null;

function clearWatchdog() {
  if (watchdog) clearTimeout(watchdog);
  watchdog = null;
}

function advance() {
  clearWatchdog();
  playingJob = null;
  notify();
  const item = queue.shift();
  if (item) start(item.jobId, item.url);
}

function armWatchdog() {
  clearWatchdog();
  const token = resourceToken;
  const armedTime = audio?.currentTime ?? 0;
  watchdog = setTimeout(() => {
    if (token !== resourceToken) return;
    // Tela bloqueada no iOS: `timeupdate` some, mas o áudio pode seguir tocando.
    if (audio && !audio.paused && audio.currentTime !== armedTime) armWatchdog();
    else advance();
  }, SPEECH_STALL_TIMEOUT_MS);
}

function player(): HTMLAudioElement | null {
  if (audio || typeof Audio === 'undefined') return audio;
  audio = new Audio();
  // Fim (ou erro) de uma fala: toca a próxima da fila (análise + resumo juntos).
  // `ended`/`error` atrasados do recurso antigo (ex.: WAV mudo do unlock) não
  // contam: o estado do elemento (`ended`/`error`) vale só para o recurso atual.
  audio.addEventListener('ended', () => {
    if (audio?.ended) advance();
  });
  audio.addEventListener('error', () => {
    if (audio?.error) advance();
  });
  // `stalled`/`abort` também disparam para o recurso ANTERIOR (troca de `src`):
  // em vez deles, um timer sem progresso libera a fila, só se o recurso é o mesmo.
  audio.addEventListener('playing', armWatchdog);
  audio.addEventListener('timeupdate', armWatchdog);
  // Pausa externa (ligação, fone desconectado) sem `ended`: libera a fila.
  audio.addEventListener('pause', () => {
    // Troca de `src` também pausa, mas o `play()` seguinte já desfez a pausa.
    if (!audio || audio.ended || !audio.paused || !playingJob) return;
    playingJob = null;
    queue.length = 0;
    notify();
  });
  return audio;
}

function start(jobId: string, url: string) {
  const element = player();
  if (!element) return;
  resourceToken += 1;
  element.src = url;
  playingJob = jobId;
  armWatchdog();
  notify();
  // Autoplay bloqueado: silêncio; sobra o botão "Ouvir de novo".
  element.play().catch(() => {
    if (playingJob !== jobId) return;
    playingJob = null;
    queue.length = 0;
    notify();
  });
}

/** Primeiro gesto do usuário no Modo Treino: libera o elemento de áudio (iOS). */
export function unlockWorkoutAudio() {
  const element = player();
  if (!element || playingJob) return;
  resourceToken += 1;
  clearWatchdog();
  element.src = silentWavUrl();
  element.play().catch(() => {});
}

// URL válida do cache ou um POST novo (um só em voo por job).
function ensureUrl(jobId: string): Promise<string | null> {
  const entry = entries.get(jobId);
  if (entry?.url && (entry.expiresAt ?? 0) > Date.now()) return Promise.resolve(entry.url);
  if (entry?.pending) return entry.pending;
  const pending = requestWorkoutSpeech(jobId).then(
    (response): string | null => {
      if (response.status === 'ready') {
        entries.set(jobId, { url: response.url, expiresAt: Date.now() + response.expires_in * 1000 - URL_EXPIRY_MARGIN_MS });
        return response.url;
      }
      entries.set(jobId, { unavailable: true });
      return null;
    },
    () => {
      entries.set(jobId, { unavailable: true });
      return null;
    },
  );
  entries.set(jobId, { pending });
  notify();
  return pending.finally(notify);
}

/**
 * Fala automática quando a avaliação/resumo fica pronto: uma única vez por `job_id`.
 * `blocked` (#701): técnica guiada aberta na tela, a fala não sai (o texto fica no card).
 */
export async function speakWorkoutJob(
  jobId: string,
  enabled: { current: boolean },
  blocked?: { current: boolean },
): Promise<void> {
  // Lê a preferência ATUAL (ref do hook), não a de quando a IA começou.
  if (!enabled.current || blocked?.current || autoplayed.has(jobId)) return;
  autoplayed.add(jobId);
  const url = await ensureUrl(jobId);
  if (!url) return;
  if (!enabled.current || blocked?.current) {
    // Desligada (ou técnica aberta) durante o POST: não toca e permite tocar depois.
    autoplayed.delete(jobId);
    return;
  }
  if (playingJob) queue.push({ jobId, url });
  else start(jobId, url);
}

/** "Ouvir de novo": reaproveita a URL; interrompe o que estiver tocando. */
export async function replayWorkoutJob(jobId: string): Promise<void> {
  const url = await ensureUrl(jobId);
  if (!url) return;
  queue.length = 0;
  start(jobId, url);
}

/** Aviso de privacidade só quando o usuário LIGOU e o servidor confirmou. */
export function shouldNotifyElevenLabs(sent: boolean, data: WorkoutSpeechPreference): boolean {
  return sent && data.enabled;
}

const PREFERENCE_KEY = ['workout-speech'] as const;

/** Preferência "Resposta falada" (servidor), só com `ia.modo_treino/editar`. */
export function useWorkoutSpeechPreference() {
  const canUse = useIaControls().canModoTreino;
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: PREFERENCE_KEY,
    queryFn: fetchWorkoutSpeechPreference,
    enabled: canUse,
    staleTime: 60_000,
    retry: false,
  });
  const mutation = useMutation({
    mutationFn: saveWorkoutSpeechPreference,
    onMutate: async (enabled: boolean) => {
      await queryClient.cancelQueries({ queryKey: PREFERENCE_KEY });
      const previous = queryClient.getQueryData<WorkoutSpeechPreference>(PREFERENCE_KEY);
      queryClient.setQueryData<WorkoutSpeechPreference>(PREFERENCE_KEY, { enabled });
      return { previous };
    },
    onError: (_error, _enabled, context) => {
      queryClient.setQueryData<WorkoutSpeechPreference>(PREFERENCE_KEY, context?.previous ?? { enabled: false });
      notifications.show({ color: 'gray', message: 'Não foi possível salvar a resposta falada.' });
    },
    onSuccess: (data, sent) => {
      queryClient.setQueryData(PREFERENCE_KEY, data);
      if (shouldNotifyElevenLabs(sent, data)) {
        notifications.show({ message: 'O texto da análise é enviado à ElevenLabs para virar áudio.' });
      }
    },
  });
  const enabled = canUse && Boolean(query.data?.enabled);
  const enabledRef = useRef(enabled);
  enabledRef.current = enabled;
  return {
    canUse,
    enabled,
    enabledRef,
    saving: mutation.isPending,
    setEnabled: (enabled: boolean) => mutation.mutate(enabled),
  };
}
