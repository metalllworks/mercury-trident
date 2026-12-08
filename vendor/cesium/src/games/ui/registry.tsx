import type { ComponentType } from 'react';
import { ClassicPlayer, SpeedrunPlayer, StockRushHost, StockRushPlayer, VaultHost, VaultPlayer, type ModeHostProps, type ModePlayerProps } from './modesBasic';
import { NitroHost, NitroPlayer, TugHost, TugPlayer, TycoonHost, TycoonPlayer } from './modesRace';
import { H2HPlayer, TerritoryHost, TerritoryPlayer } from './modesArena';

export const PLAYER_UI: Record<string, ComponentType<ModePlayerProps>> = {
  classic: ClassicPlayer,
  speedrun: SpeedrunPlayer,
  vault: VaultPlayer,
  stock_rush: StockRushPlayer,
  nitro: NitroPlayer,
  tycoon: TycoonPlayer,
  tug_of_war: TugPlayer,
  head2head: H2HPlayer,
  territory: TerritoryPlayer,
};

/** Host (projector) views that only need the HostView. Head2Head is wired in the host page. */
export const HOST_UI: Record<string, ComponentType<ModeHostProps>> = {
  vault: VaultHost,
  stock_rush: StockRushHost,
  nitro: NitroHost,
  tycoon: TycoonHost,
  tug_of_war: TugHost,
  territory: TerritoryHost,
};
