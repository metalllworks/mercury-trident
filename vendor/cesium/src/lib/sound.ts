import { getPrefs } from './prefs';

/** Tiny synthesized sound effects (no audio files to load). */
let ctx: AudioContext | null = null;

function audio(): AudioContext | null {
  if (typeof window === 'undefined') return null;
  if (!ctx) {
    const Ctor = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctor) return null;
    ctx = new Ctor();
  }
  if (ctx.state === 'suspended') void ctx.resume();
  return ctx;
}

function tone(freq: number, start: number, dur: number, type: OscillatorType = 'sine', gain = 0.08) {
  const a = audio();
  if (!a) return;
  const o = a.createOscillator();
  const g = a.createGain();
  o.type = type;
  o.frequency.setValueAtTime(freq, a.currentTime + start);
  g.gain.setValueAtTime(0.0001, a.currentTime + start);
  g.gain.exponentialRampToValueAtTime(gain, a.currentTime + start + 0.01);
  g.gain.exponentialRampToValueAtTime(0.0001, a.currentTime + start + dur);
  o.connect(g).connect(a.destination);
  o.start(a.currentTime + start);
  o.stop(a.currentTime + start + dur + 0.02);
}

export type Sfx = 'correct' | 'wrong' | 'click' | 'coin' | 'win' | 'hit' | 'alert' | 'tick';

export function play(sfx: Sfx) {
  if (!getPrefs().sound) return;
  try {
    switch (sfx) {
      case 'correct': tone(660, 0, 0.12, 'triangle'); tone(990, 0.09, 0.18, 'triangle'); break;
      case 'wrong': tone(220, 0, 0.18, 'sawtooth', 0.05); tone(160, 0.12, 0.25, 'sawtooth', 0.05); break;
      case 'click': tone(880, 0, 0.05, 'square', 0.03); break;
      case 'coin': tone(988, 0, 0.08, 'square', 0.04); tone(1319, 0.07, 0.2, 'square', 0.04); break;
      case 'win': [523, 659, 784, 1047].forEach((f, i) => tone(f, i * 0.12, 0.3, 'triangle')); break;
      case 'hit': tone(120, 0, 0.12, 'square', 0.07); break;
      case 'alert': tone(740, 0, 0.12, 'sine', 0.07); tone(740, 0.18, 0.12, 'sine', 0.07); break;
      case 'tick': tone(1200, 0, 0.03, 'sine', 0.03); break;
    }
  } catch {
    /* audio blocked — ignore */
  }
}
