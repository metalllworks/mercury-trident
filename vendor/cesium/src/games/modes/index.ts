import type { ModeModule, PlayerInfo } from '../engine/types';
import { classic } from './classic';
import { speedrun } from './speedrun';
import { vault } from './vault';
import { nitro } from './nitro';
import { tycoon } from './tycoon';
import { stockRush } from './stockRush';
import { head2head } from './head2head';
import { tugOfWar } from './tugOfWar';
import { territory } from './territory';

export const MODULES: Record<string, ModeModule> = {
  classic: classic as ModeModule,
  speedrun: speedrun as ModeModule,
  vault: vault as ModeModule,
  nitro: nitro as ModeModule,
  tycoon: tycoon as ModeModule,
  stock_rush: stockRush as ModeModule,
  head2head: head2head as ModeModule,
  tug_of_war: tugOfWar as ModeModule,
  territory: territory as ModeModule,
};

export function getModule(mode: string): ModeModule {
  const m = MODULES[mode];
  if (!m) throw new Error(`Unknown game mode: ${mode}`);
  return m;
}

/** Solo games get a few friendly rivals so leaderboards and steals have targets. */
export function soloBots(mode: string): PlayerInfo[] {
  const bots: PlayerInfo[] = [
    { id: 'bot-neon', name: 'Neon (bot)', look: { color: '#22c55e', head: 'head_beanie', face: 'face_glasses', body: null, background: null }, isBot: true, skill: 0.62 },
    { id: 'bot-argon', name: 'Argon (bot)', look: { color: '#f59e0b', head: 'head_cap', face: null, body: 'body_scarf', background: null }, isBot: true, skill: 0.7 },
    { id: 'bot-xenon', name: 'Xenon (bot)', look: { color: '#3b7dd8', head: 'head_headphones', face: 'face_shades', body: null, background: null }, isBot: true, skill: 0.78 },
  ];
  if (mode === 'vault' || mode === 'nitro') return bots;
  if (mode === 'tycoon') return bots.slice(0, 2);
  return [];
}
