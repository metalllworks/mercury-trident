import type { RealtimeChannel } from '@supabase/supabase-js';
import { supabase } from '@/lib/supabase';

const DEBUG = (() => {
  try {
    return localStorage.getItem('cesium:debug') === '1';
  } catch {
    return false;
  }
})();

export type Handler = (event: string, payload: Record<string, unknown>) => void;

/**
 * One private Supabase broadcast channel with automatic re-subscribe and a small send queue.
 * Topics:  live:<session>:all        host → class
 *          live:<session>:p:<user>   host ↔ one player
 */
export class LiveChannel {
  readonly topic: string;
  private ch: RealtimeChannel | null = null;
  private handler: Handler;
  private queue: { event: string; payload: Record<string, unknown> }[] = [];
  private closed = false;
  private retryTimer: number | null = null;
  private attempts = 0;
  status: 'idle' | 'joining' | 'joined' | 'error' = 'idle';
  onStatus?: (s: LiveChannel['status']) => void;

  constructor(topic: string, handler: Handler) {
    this.topic = topic;
    this.handler = handler;
  }

  join(delayMs = 0) {
    if (this.closed) return;
    if (this.retryTimer !== null) {
      window.clearTimeout(this.retryTimer);
      this.retryTimer = null;
    }
    if (delayMs > 0) {
      this.retryTimer = window.setTimeout(() => {
        this.retryTimer = null;
        this.join(0);
      }, delayMs);
      return;
    }
    this.setStatus('joining');
    void this.create();
  }

  /** supabase.channel() returns an existing channel with the same topic, so make sure any old one is gone first. */
  private async create() {
    const realtimeTopic = `realtime:${this.topic}`;
    this.ch = null; // ignore status callbacks from the channel being replaced
    for (let i = 0; i < 10; i++) {
      const existing = supabase.getChannels().find((c) => c.topic === realtimeTopic);
      if (!existing) break;
      await supabase.removeChannel(existing);
      if (supabase.getChannels().includes(existing)) await new Promise((r) => setTimeout(r, 200));
    }
    if (this.closed) return;
    if (supabase.getChannels().some((c) => c.topic === realtimeTopic)) {
      this.setStatus('error');
      this.scheduleRetry();
      return;
    }
    const ch = supabase.channel(this.topic, { config: { private: true, broadcast: { self: false, ack: false } } });
    ch.on('broadcast', { event: '*' }, (msg) => {
      if (this.closed) return;
      const payload = (msg.payload ?? {}) as Record<string, unknown>;
      this.handler(msg.event, payload);
    });
    ch.subscribe((status, err) => {
      if (DEBUG) console.debug('[cesium-rt]', this.topic, status, err?.message ?? '');
      if (this.closed || this.ch !== ch) return;
      if (status === 'SUBSCRIBED') {
        this.attempts = 0;
        this.setStatus('joined');
        const q = this.queue;
        this.queue = [];
        q.forEach((m) => this.send(m.event, m.payload));
      } else if (status === 'CHANNEL_ERROR' || status === 'TIMED_OUT' || status === 'CLOSED') {
        this.setStatus('error');
        this.scheduleRetry();
      }
    });
    this.ch = ch;
  }

  private scheduleRetry() {
    if (this.closed || this.retryTimer !== null) return;
    this.attempts += 1;
    const wait = Math.min(15_000, 800 * 2 ** Math.min(this.attempts, 4)) + Math.random() * 800;
    this.retryTimer = window.setTimeout(() => {
      this.retryTimer = null;
      this.join(0);
    }, wait);
  }

  get joined(): boolean {
    return this.status === 'joined';
  }

  private setStatus(s: LiveChannel['status']) {
    this.status = s;
    this.onStatus?.(s);
  }

  send(event: string, payload: Record<string, unknown>) {
    if (this.closed) return;
    if (!this.ch || this.status !== 'joined') {
      this.queue.push({ event, payload });
      if (this.queue.length > 50) this.queue.splice(0, this.queue.length - 50);
      return;
    }
    void this.ch.send({ type: 'broadcast', event, payload: { ...payload, t: Date.now() } });
  }

  close() {
    this.closed = true;
    if (this.retryTimer !== null) window.clearTimeout(this.retryTimer);
    if (this.ch) void supabase.removeChannel(this.ch);
    this.ch = null;
  }
}

export const allTopic = (sessionId: string) => `live:${sessionId}:all`;
export const playerTopic = (sessionId: string, userId: string) => `live:${sessionId}:p:${userId}`;

/** Keeps a smoothed estimate of (host clock − my clock). */
export class ClockSync {
  private samples: number[] = [];
  offset = 0;
  add(hostTime: unknown) {
    if (typeof hostTime !== 'number') return;
    this.samples.push(hostTime - Date.now());
    if (this.samples.length > 9) this.samples.shift();
    const sorted = [...this.samples].sort((a, b) => a - b);
    this.offset = sorted[Math.floor(sorted.length / 2)]!;
  }
  /** host-clock "now" */
  now(): number {
    return Date.now() + this.offset;
  }
  /** convert a host timestamp to local time */
  toLocal(hostTs: number): number {
    return hostTs - this.offset;
  }
}
