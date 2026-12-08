import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useAuth, useMe } from '@/auth/AuthProvider';
import { friendlyError } from '@/lib/errors';
import { toast } from '@/components/toast';
import { play } from '@/lib/sound';
import { PageLoader } from '@/components/Spinner';
import { Avatar, ItemPreview, RARITY_COLOR } from '@/features/avatar/Avatar';
import { lookFromProfile, type Item } from '@/lib/types';

export function useCatalog() {
  return useQuery({
    queryKey: ['catalog'],
    staleTime: Infinity,
    queryFn: async () => {
      const [items, packs, pi] = await Promise.all([
        supabase.from('ce_items').select('*').order('slot').order('sort'),
        supabase.from('ce_packs').select('*').order('sort'),
        supabase.from('ce_pack_items').select('*'),
      ]);
      if (items.error) throw items.error;
      if (packs.error) throw packs.error;
      if (pi.error) throw pi.error;
      return { items: items.data, packs: packs.data, packItems: pi.data };
    },
  });
}

export function useInventory() {
  const me = useMe();
  return useQuery({
    queryKey: ['inventory', me.id],
    queryFn: async () => {
      const { data, error } = await supabase.from('ce_inventory').select('item_id, quantity, first_acquired_at').eq('user_id', me.id);
      if (error) throw error;
      return new Map(data.map((r) => [r.item_id, r]));
    },
  });
}

type ShopTab = 'head' | 'background';

export function ShopPage() {
  const me = useMe();
  const { refreshProfile } = useAuth();
  const qc = useQueryClient();
  const catalog = useCatalog();
  const inv = useInventory();
  const [busy, setBusy] = useState<string | null>(null);
  const [tab, setTab] = useState<ShopTab>('head');
  const [peek, setPeek] = useState<Item | null>(null);

  async function wear(i: Item | null, slot: ShopTab) {
    const id = i?.id ?? null;
    const { error } = await supabase.from('ce_profiles').update(slot === 'head' ? { equipped_head: id } : { equipped_background: id }).eq('id', me.id);
    if (error) return toast(friendlyError(error), 'error');
    await refreshProfile();
  }

  async function buy(i: Item) {
    setBusy(i.id);
    const { error } = await supabase.rpc('ce_purchase_item', { p_item_id: i.id });
    setBusy(null);
    if (error) return toast(friendlyError(error), 'error');
    play('coin');
    await refreshProfile();
    void qc.invalidateQueries({ queryKey: ['inventory'] });
    await wear(i, i.slot as ShopTab);
    toast(`${i.name} is yours`, 'success');
  }

  if (catalog.isLoading || inv.isLoading) return <PageLoader />;
  const owned = inv.data!;
  const list = catalog.data!.items
    .filter((i) => i.slot === tab && i.price !== null)
    .sort((a, b) => (a.price ?? 0) - (b.price ?? 0) || a.name.localeCompare(b.name));
  const worn = tab === 'head' ? me.equipped_head : me.equipped_background;
  const look = { ...lookFromProfile(me), ...(peek ? (peek.slot === 'head' ? { head: peek.id } : { background: peek.id }) : {}) };

  return (
    <div className="grid gap-6 lg:h-full lg:grid-cols-[280px_minmax(0,1fr)]">
      <aside className="flex flex-col items-center gap-4 rounded-3xl border border-white/10 bg-white/[0.04] p-6 text-center lg:self-start">
        <Avatar look={look} size={200} />
        <div>
          <p className="text-xl font-bold">{me.display_name}</p>
          <p className="mt-1 text-sm text-white/60">{peek ? `Trying on ${peek.name}` : 'Hover an item to try it on'}</p>
        </div>
        <div className="w-full rounded-2xl bg-black/40 px-4 py-3">
          <p className="text-xs uppercase tracking-wider text-white/50">Your coins</p>
          <p className="text-3xl font-bold tabular-nums">{me.coins.toLocaleString()}</p>
        </div>
        <p className="text-xs text-white/50">Earn coins by finishing work, playing live games and your daily reward.</p>
      </aside>

      <section className="min-w-0 lg:flex lg:min-h-0 lg:flex-col">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="mr-4 text-4xl font-bold">Shop</h1>
          {([['head', 'Hats'], ['background', 'Backgrounds']] as const).map(([k, n]) => (
            <button key={k} onClick={() => setTab(k)} aria-pressed={tab === k}
              className={clsx('rounded-full px-4 py-1.5 text-sm font-semibold transition', tab === k ? 'bg-cs text-white' : 'bg-white/5 text-white/70 hover:bg-white/10')}>{n}</button>
          ))}
          {worn && <button className="ml-auto text-sm text-white/60 underline-offset-4 hover:underline" onClick={() => wear(null, tab)}>Take off {tab === 'head' ? 'hat' : 'background'}</button>}
        </div>
        <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4 lg:min-h-0 lg:flex-1 lg:content-start lg:overflow-y-auto lg:pr-1 scrollbar-thin">
          {list.map((i) => {
            const has = owned.has(i.id);
            const on = worn === i.id;
            const short = me.coins < (i.price ?? 0);
            return (
              <div key={i.id} onMouseEnter={() => setPeek(i)} onMouseLeave={() => setPeek(null)} onFocus={() => setPeek(i)}
                className={clsx('flex flex-col items-center rounded-2xl border p-3 text-center transition', on ? 'border-cs-bright bg-cs/15' : 'border-white/10 bg-white/[0.03] hover:border-white/30')}>
                {tab === 'head'
                  ? <ItemPreview itemId={i.id} slot="head" size={104} baseColor={me.avatar_color} photo={lookFromProfile(me).photo} />
                  : <Avatar look={{ ...lookFromProfile(me), background: i.id }} size={104} />}
                <p className="mt-2 font-semibold leading-tight">{i.name}</p>
                <p className="text-xs capitalize" style={{ color: RARITY_COLOR[i.rarity] }}>{i.rarity}</p>
                {has
                  ? <button className={clsx('btn-sm mt-2 w-full', on ? 'btn-ghost' : 'btn-primary')} onClick={() => wear(on ? null : i, tab)}>{on ? 'Wearing' : 'Wear'}</button>
                  : <button className="btn-primary btn-sm mt-2 w-full" disabled={!!busy || short} onClick={() => buy(i)}>{busy === i.id ? 'Buying…' : `${i.price} coins`}</button>}
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
