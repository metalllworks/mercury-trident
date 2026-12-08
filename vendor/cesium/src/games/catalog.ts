import type { PlayType } from '@/lib/types';

export type LiveModeId = 'stock_rush' | 'head2head' | 'vault' | 'nitro' | 'tug_of_war' | 'tycoon' | 'territory';
export type SoloModeId = 'classic' | 'vault' | 'nitro' | 'tycoon' | 'speedrun';
export type TeamModeId = 'classic' | 'nitro_relay' | 'territory' | 'team_vault';
export type ModeId = LiveModeId | SoloModeId | TeamModeId;

export interface ModeInfo {
  id: ModeId;
  name: string;
  tagline: string;
  howTo: string[];
  color: string;
  accent: string;
  playTypes: PlayType[];
  /** default length in minutes for live games */
  defaultMinutes?: number;
  minPlayers?: number;
}

export const MODES: Record<ModeId, ModeInfo> = {
  stock_rush: {
    id: 'stock_rush', name: 'Stock Rush', color: '#0f9d58', accent: '#b6ffcf',
    tagline: 'Answer to make trades. Hack other players for their cash.',
    howTo: [
      'Each right answer lets you pick one of three trades: cash, a multiplier or a hack.',
      'To hack someone, guess their password from three options and take some of their cash.',
      "You never see your own password, so anyone can be hacked.",
      'Most cash when time runs out wins.',
    ],
    playTypes: ['live'], defaultMinutes: 7,
  },
  head2head: {
    id: 'head2head', name: 'Head2Head', color: '#d63a3a', accent: '#ffd0d0',
    tagline: 'Everyone gets the same question. The slowest 5% drop out each round.',
    howTo: [
      'Everyone gets the same question at the same time.',
      'A right answer scores more the faster you give it.',
      'After each round the bottom 5% are eliminated.',
      'Last one standing wins.',
    ],
    playTypes: ['live'], defaultMinutes: 15, minPlayers: 2,
  },
  vault: {
    id: 'vault', name: 'Treasure Vault', color: '#c99a06', accent: '#fff1a8',
    tagline: 'Answer to open vaults. Most gold at the end wins.',
    howTo: [
      'Each right answer lets you open one of three vaults.',
      'A vault might hold gold, a multiplier, a steal, a swap, or nothing.',
      'Most gold at the end wins.',
    ],
    playTypes: ['live', 'solo'], defaultMinutes: 7,
  },
  nitro: {
    id: 'nitro', name: 'Nitro Race', color: '#3b7dd8', accent: '#cfe3ff',
    tagline: 'Each right answer moves your car. First to the line wins.',
    howTo: [
      'Correct answers push your racer forward.',
      'Three right in a row gives you a turbo boost.',
      'Every fourth right answer gives you a power-up: nitro, oil slick or shield.',
      'First across the line wins.',
    ],
    playTypes: ['live', 'solo'], defaultMinutes: 8,
  },
  tug_of_war: {
    id: 'tug_of_war', name: 'Tug of War', color: '#e07a2e', accent: '#ffe0c4',
    tagline: 'Two teams, one rope. Right answers pull it your way.',
    howTo: [
      'The class is split into two even teams for you.',
      'Each correct answer pulls the rope toward your side.',
      'Pull the flag across your line to win.',
    ],
    playTypes: ['live'], defaultMinutes: 6, minPlayers: 2,
  },
  tycoon: {
    id: 'tycoon', name: 'Tycoon', color: '#e2361f', accent: '#ffd9cf',
    tagline: 'Answers earn cash. Spend it on machines that earn more.',
    howTo: [
      'Each correct answer earns cash.',
      'Buy machines that earn money every second.',
      'Upgrade how much each answer is worth.',
      'Most money at the end wins.',
    ],
    playTypes: ['live', 'solo'], defaultMinutes: 8,
  },
  territory: {
    id: 'territory', name: 'Territory', color: '#2f9e8f', accent: '#c9f5ee',
    tagline: 'Right answers earn land. Take tiles from other players.',
    howTo: [
      'Each correct answer earns a claim.',
      'Claiming an empty tile next to yours costs 1. Taking someone else’s costs 2.',
      'Most land wins.',
    ],
    playTypes: ['live', 'team'], defaultMinutes: 7,
  },
  classic: {
    id: 'classic', name: 'Classic', color: '#c92a16', accent: '#ffd9cf',
    tagline: 'Just the questions.',
    howTo: ['Answer every question.', 'See the right answer after each one.', 'Your score is your first-try accuracy.'],
    playTypes: ['solo', 'team'],
  },
  speedrun: {
    id: 'speedrun', name: 'Speed Run', color: '#0f8fb3', accent: '#c8f1ff',
    tagline: 'Get through the set fast. Each miss costs 5 seconds.',
    howTo: [
      'Answer every question correctly, as fast as you can.',
      'Wrong answers add 5 seconds and come back later.',
      'Your grade is still your first-try accuracy.',
    ],
    playTypes: ['solo'],
  },
  nitro_relay: {
    id: 'nitro_relay', name: 'Nitro Relay', color: '#3b7dd8', accent: '#cfe3ff',
    tagline: 'Your team shares one car, and every right answer moves it.',
    howTo: ['Teams are picked for you.', 'Every correct answer from anyone on your team moves your car.', 'Furthest team wins.'],
    playTypes: ['team'],
  },
  team_vault: {
    id: 'team_vault', name: 'Team Vault', color: '#c99a06', accent: '#fff1a8',
    tagline: 'Your team shares one bank. Open vaults and take from other teams.',
    howTo: ['Answer correctly to earn vault keys.', 'Spend keys to open vaults for your team bank.', 'Richest team wins.'],
    playTypes: ['team'],
  },
};

export const LIVE_MODES: LiveModeId[] = ['stock_rush', 'head2head', 'vault', 'nitro', 'tug_of_war', 'tycoon', 'territory'];
export const SOLO_MODES: SoloModeId[] = ['classic', 'vault', 'nitro', 'tycoon', 'speedrun'];
export const TEAM_MODES: TeamModeId[] = ['classic', 'nitro_relay', 'territory', 'team_vault'];

const RETIRED: Record<string, string> = { ffa_fight: 'FFA Fight (retired)' };

export function modeInfo(id: string): ModeInfo {
  return MODES[id as ModeId] ?? {
    // Retired modes still show up in old results.
    id: id as ModeId, name: RETIRED[id] ?? id, tagline: '', howTo: [], color: '#c92a16', accent: '#ffd9cf', playTypes: [],
  };
}

export const PLAY_TYPE_LABEL: Record<PlayType, string> = {
  live: 'Live Play',
  team: 'Team Play',
  solo: 'Solo Play',
};
