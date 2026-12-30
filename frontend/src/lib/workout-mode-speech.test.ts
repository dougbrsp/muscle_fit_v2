import { MantineProvider } from '@mantine/core';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { theme } from '@/theme';

// #626: fala do Modo Treino — cache por job, autoplay único, falha silenciosa.
const apiFetch = vi.fn();
vi.mock('./api', async (importOriginal) => ({ ...(await importOriginal<typeof import('./api')>()), apiFetch }));

class FakeAudio {
  static instances: FakeAudio[] = [];
  static playResult: () => Promise<void> = () => Promise.resolve();
  _src = '';
  paused = false;
  ended = false;
  error: unknown = null;
  currentTime = 0;
  handlers: Record<string, Array<() => void>> = {};
  play = vi.fn(() => FakeAudio.playResult());
  constructor() {
    FakeAudio.instances.push(this);
  }
  get src() {
    return this._src;
  }
  // Trocar o recurso zera o estado do elemento, como no navegador.
  set src(value: string) {
    this._src = value;
    this.ended = false;
    this.error = null;
  }
  addEventListener(event: string, handler: () => void) {
    (this.handlers[event] ??= []).push(handler);
  }
  // `stale`: evento atrasado de um recurso antigo (o estado do elemento não muda).
  emit(event: string, stale = false) {
    if (!stale && event === 'ended') this.ended = true;
    if (!stale && event === 'error') this.error = new Error('media');
    (this.handlers[event] ?? []).forEach((handler) => handler());
  }
}

let speech: typeof import('./workout-mode-speech');

const ON = { current: true };

function speechCalls() {
  return apiFetch.mock.calls.filter(([path]) => path === '/workout-mode/speech');
}

function ready(url: string, expiresIn = 300) {
  return { status: 'ready', url, expires_in: expiresIn };
}

beforeEach(async () => {
  vi.resetModules();
  apiFetch.mockReset();
  FakeAudio.instances = [];
  FakeAudio.playResult = () => Promise.resolve();
  vi.stubGlobal('Audio', FakeAudio);
  speech = await import('./workout-mode-speech');
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('fala do Modo Treino', () => {
  it('preferência desligada não chama a API nem toca', async () => {
    await speech.speakWorkoutJob('j1', { current: false });
    expect(apiFetch).not.toHaveBeenCalled();
    expect(FakeAudio.instances).toHaveLength(0);
  });

  it('técnica guiada aberta: não fala; se abrir durante o POST, também não, e o job segue falável', async () => {
    apiFetch.mockResolvedValue(ready('https://a/1.mp3'));
    await speech.speakWorkoutJob('j1', ON, { current: true });
    expect(apiFetch).not.toHaveBeenCalled();
    const blocked = { current: false };
    const pending = speech.speakWorkoutJob('j2', ON, blocked);
    blocked.current = true;
    await pending;
    expect(FakeAudio.instances.flatMap((audio) => audio.play.mock.calls)).toHaveLength(0);
    await speech.speakWorkoutJob('j2', ON);
    expect(FakeAudio.instances[0].play).toHaveBeenCalledTimes(1);
  });

  it('toca uma única vez por job, mesmo pedido de novo', async () => {
    apiFetch.mockResolvedValue(ready('https://a/1.mp3'));
    await speech.speakWorkoutJob('j1', ON);
    await speech.speakWorkoutJob('j1', ON);
    expect(speechCalls()).toHaveLength(1);
    expect(apiFetch).toHaveBeenCalledWith('/workout-mode/speech', expect.objectContaining({ method: 'POST', body: JSON.stringify({ job_id: 'j1' }) }));
    expect(FakeAudio.instances).toHaveLength(1);
    expect(FakeAudio.instances[0].play).toHaveBeenCalledTimes(1);
    expect(FakeAudio.instances[0].src).toBe('https://a/1.mp3');
    expect(speech.workoutSpeechState('j1')).toBe('playing');
  });

  it('"Ouvir de novo" reaproveita a URL sem novo POST', async () => {
    apiFetch.mockResolvedValue(ready('https://a/1.mp3'));
    await speech.speakWorkoutJob('j1', ON);
    FakeAudio.instances[0].emit('ended');
    await speech.replayWorkoutJob('j1');
    expect(speechCalls()).toHaveLength(1);
    expect(FakeAudio.instances[0].play).toHaveBeenCalledTimes(2);
  });

  it('URL expirada refaz o POST', async () => {
    vi.useFakeTimers();
    apiFetch.mockResolvedValueOnce(ready('https://a/1.mp3', 60)).mockResolvedValueOnce(ready('https://a/2.mp3', 60));
    await speech.speakWorkoutJob('j1', ON);
    vi.advanceTimersByTime(61_000);
    await speech.replayWorkoutJob('j1');
    expect(speechCalls()).toHaveLength(2);
    expect(FakeAudio.instances[0].src).toBe('https://a/2.mp3');
  });

  it('pedidos simultâneos do mesmo job fazem um só POST', async () => {
    apiFetch.mockResolvedValue(ready('https://a/1.mp3'));
    await Promise.all([speech.speakWorkoutJob('j1', ON), speech.replayWorkoutJob('j1')]);
    expect(speechCalls()).toHaveLength(1);
  });

  it.each([
    ['unavailable', { status: 'unavailable', reason: 'quota' }],
    ['disabled', { status: 'disabled' }],
  ])('%s: não toca e marca indisponível', async (_name, response) => {
    apiFetch.mockResolvedValue(response);
    await speech.speakWorkoutJob('j1', ON);
    expect(FakeAudio.instances).toHaveLength(0);
    expect(speech.workoutSpeechState('j1')).toBe('unavailable');
  });

  it('erro da API (404/409/rede) vira indisponível, sem lançar', async () => {
    apiFetch.mockRejectedValue(new Error('409'));
    await expect(speech.replayWorkoutJob('j1')).resolves.toBeUndefined();
    expect(speech.workoutSpeechState('j1')).toBe('unavailable');
  });

  it('play() rejeitado (autoplay bloqueado) não lança e libera o estado', async () => {
    FakeAudio.playResult = () => Promise.reject(new Error('NotAllowedError'));
    apiFetch.mockResolvedValue(ready('https://a/1.mp3'));
    await expect(speech.speakWorkoutJob('j1', ON)).resolves.toBeUndefined();
    await Promise.resolve();
    expect(speech.workoutSpeechState('j1')).toBe('idle');
  });

  it('pausa externa sem fim libera a fila (próxima fala não fica presa)', async () => {
    apiFetch.mockResolvedValueOnce(ready('https://a/1.mp3')).mockResolvedValueOnce(ready('https://a/2.mp3'));
    await speech.speakWorkoutJob('j1', ON);
    const element = FakeAudio.instances[0];
    element.paused = true;
    element.emit('pause');
    expect(speech.workoutSpeechState('j1')).toBe('idle');
    await speech.speakWorkoutJob('j2', ON);
    expect(element.src).toBe('https://a/2.mp3');
  });

  it('ligar no meio do polling faz tocar ao resolver (lê a preferência atual)', async () => {
    const pref = { current: false };
    let resolve: (value: unknown) => void = () => {};
    apiFetch.mockReturnValueOnce(new Promise((r) => (resolve = r)));
    const done = speech.speakWorkoutJob('j9', pref);
    expect(apiFetch).not.toHaveBeenCalled(); // desligada na hora de resolver: nada
    pref.current = true;
    const run = speech.speakWorkoutJob('j9', pref);
    resolve(ready('https://a/9.mp3'));
    await Promise.all([done, run]);
    expect(FakeAudio.instances[0].src).toBe('https://a/9.mp3');
  });

  it('desligar durante o POST não toca', async () => {
    const pref = { current: true };
    apiFetch.mockImplementationOnce(async () => {
      pref.current = false;
      return ready('https://a/8.mp3');
    });
    await speech.speakWorkoutJob('j8', pref);
    expect(FakeAudio.instances).toHaveLength(0);
  });

  it('abort da troca de src não zera o job atual; áudio mudo é blob:, nunca data:', async () => {
    apiFetch.mockResolvedValueOnce(ready('https://a/1.mp3')).mockResolvedValueOnce(ready('https://a/2.mp3'));
    await speech.speakWorkoutJob('j1', ON);
    await speech.speakWorkoutJob('j2', ON);
    FakeAudio.instances[0].emit('ended');
    expect(FakeAudio.instances[0].src).toBe('https://a/2.mp3');
    FakeAudio.instances[0].emit('abort');
    FakeAudio.instances[0].emit('stalled');
    expect(speech.workoutSpeechState('j2')).toBe('playing');
    speech.unlockWorkoutAudio();
    expect(FakeAudio.instances[0].src).toBe('https://a/2.mp3');
    FakeAudio.instances[0].emit('ended');
    speech.unlockWorkoutAudio();
    expect(FakeAudio.instances[0].src).toMatch(/^blob:/);
  });

  it('timer de segurança avança só o recurso travado', async () => {
    vi.useFakeTimers();
    apiFetch.mockResolvedValueOnce(ready('https://a/1.mp3')).mockResolvedValueOnce(ready('https://a/2.mp3'));
    await speech.speakWorkoutJob('j1', ON);
    await speech.speakWorkoutJob('j2', ON);
    const element = FakeAudio.instances[0];
    vi.advanceTimersByTime(speech.SPEECH_STALL_TIMEOUT_MS - 1);
    element.emit('timeupdate');
    vi.advanceTimersByTime(speech.SPEECH_STALL_TIMEOUT_MS - 1);
    expect(element.src).toBe('https://a/1.mp3');
    vi.advanceTimersByTime(1);
    expect(element.src).toBe('https://a/2.mp3');
    expect(speech.workoutSpeechState('j2')).toBe('playing');
    // o timer do j1 não pode derrubar o j2: só o do j2 vale.
    vi.advanceTimersByTime(speech.SPEECH_STALL_TIMEOUT_MS - 2);
    expect(speech.workoutSpeechState('j2')).toBe('playing');
  });

  it('timer de 10 s não corta áudio que segue tocando; pausado ou parado avança', async () => {
    vi.useFakeTimers();
    apiFetch.mockResolvedValueOnce(ready('https://a/1.mp3')).mockResolvedValueOnce(ready('https://a/2.mp3'));
    await speech.speakWorkoutJob('j1', ON);
    await speech.speakWorkoutJob('j2', ON);
    const element = FakeAudio.instances[0];
    element.currentTime = 3; // avançou sem `timeupdate` (tela bloqueada)
    vi.advanceTimersByTime(speech.SPEECH_STALL_TIMEOUT_MS);
    expect(element.src).toBe('https://a/1.mp3');
    expect(speech.workoutSpeechState('j1')).toBe('playing');
    vi.advanceTimersByTime(speech.SPEECH_STALL_TIMEOUT_MS); // sem progresso desde o rearme
    expect(element.src).toBe('https://a/2.mp3');
    element.currentTime = 9;
    element.paused = true;
    vi.advanceTimersByTime(speech.SPEECH_STALL_TIMEOUT_MS); // pausado: avança mesmo com tempo novo
    expect(speech.workoutSpeechState('j2')).toBe('idle');
  });

  it('ended/error atrasado do WAV mudo não derruba a fala real', async () => {
    apiFetch.mockResolvedValue(ready('https://a/1.mp3'));
    speech.unlockWorkoutAudio();
    await speech.speakWorkoutJob('j1', ON);
    const element = FakeAudio.instances[0];
    element.emit('ended', true);
    element.emit('error', true);
    expect(speech.workoutSpeechState('j1')).toBe('playing');
  });

  it('play() rejeitado de um job antigo não limpa a fila nem o job atual', async () => {
    let rejectFirst: (error: Error) => void = () => {};
    apiFetch.mockResolvedValueOnce(ready('https://a/1.mp3')).mockResolvedValueOnce(ready('https://a/3.mp3')).mockResolvedValueOnce(ready('https://a/4.mp3'));
    FakeAudio.playResult = () => new Promise<void>((_, reject) => (rejectFirst = reject));
    await speech.speakWorkoutJob('j1', ON);
    FakeAudio.playResult = () => Promise.resolve();
    await speech.replayWorkoutJob('j3'); // troca o job atual
    await speech.speakWorkoutJob('j4', ON); // na fila
    rejectFirst(new Error('AbortError'));
    await Promise.resolve();
    await Promise.resolve();
    expect(speech.workoutSpeechState('j3')).toBe('playing');
    FakeAudio.instances[0].emit('ended');
    expect(FakeAudio.instances[0].src).toBe('https://a/4.mp3');
  });

  it('segunda fala automática espera a primeira terminar', async () => {
    apiFetch.mockResolvedValueOnce(ready('https://a/1.mp3')).mockResolvedValueOnce(ready('https://a/2.mp3'));
    await speech.speakWorkoutJob('j1', ON);
    await speech.speakWorkoutJob('j2', ON);
    const element = FakeAudio.instances[0];
    expect(element.src).toBe('https://a/1.mp3');
    element.emit('ended');
    expect(element.src).toBe('https://a/2.mp3');
    expect(speech.workoutSpeechState('j2')).toBe('playing');
  });
});

describe('aviso da ElevenLabs', () => {
  it('só avisa ao ligar com sucesso; desligar ou falha não avisam', async () => {
    const speech = await import('./workout-mode-speech');
    expect(speech.shouldNotifyElevenLabs(true, { enabled: true })).toBe(true);
    expect(speech.shouldNotifyElevenLabs(false, { enabled: false })).toBe(false);
    expect(speech.shouldNotifyElevenLabs(true, { enabled: false })).toBe(false);
  });
});

// `SpeechReplayButton` mora aqui: o vitest só coleta `*.test.ts` (ver vitest.config).
describe('SpeechReplayButton', () => {
  async function render(jobId: string | null) {
    const { SpeechReplayButton } = await import('@/app/(fullscreen)/modo-treino/SpeechReplayButton');
    return renderToStaticMarkup(createElement(MantineProvider, { theme }, createElement(SpeechReplayButton, { jobId }))).replace(
      /<style[^>]*>[\s\S]*?<\/style>/g,
      '',
    );
  }

  it('sem job_id não desenha o botão', async () => {
    expect(await render(null)).not.toContain('<button');
  });

  it('parado: "Ouvir de novo"', async () => {
    expect(await render('j1')).toContain('aria-label="Ouvir de novo"');
  });

  it('carregando, tocando e indisponível', async () => {
    let resolve: (value: unknown) => void = () => {};
    apiFetch.mockReturnValueOnce(new Promise((r) => (resolve = r)));
    const pending = speech.speakWorkoutJob('j1', ON);
    expect(await render('j1')).toContain('aria-label="Carregando áudio"');
    resolve(ready('https://a/1.mp3'));
    await pending;
    expect(await render('j1')).toContain('aria-label="Tocando áudio"');
    apiFetch.mockResolvedValueOnce({ status: 'unavailable', reason: 'quota' });
    await speech.speakWorkoutJob('j2', ON);
    expect(await render('j2')).toContain('aria-label="Áudio indisponível"');
  });
});

describe('WorkoutModeShell: alternador de voz', () => {
  it('rótulo curto, aria-label completo e desabilitado enquanto salva', async () => {
    const { WorkoutModeShell } = await import('@/app/(fullscreen)/modo-treino/WorkoutModeShell');
    const html = renderToStaticMarkup(
      createElement(MantineProvider, { theme }, createElement(WorkoutModeShell as never, { onExit: () => {}, inSession: true, speechToggle: { checked: true, onChange: () => {}, disabled: true } }, null)),
    );
    expect(html).toContain('aria-label="Resposta falada"');
    expect(html).toMatch(/<input[^>]*aria-label="Resposta falada"[^>]*disabled|<input[^>]*disabled[^>]*aria-label="Resposta falada"/);
  });
});
