import { useState } from 'react';
import { Link, NavLink, useParams } from 'react-router';
import clsx from 'clsx';
import { supabase } from '@/lib/supabase';
import { useAuth, useMe } from '@/auth/AuthProvider';
import { friendlyError } from '@/lib/errors';
import { toast } from '@/components/toast';
import { PageLoader } from '@/components/Spinner';
import { EmptyState } from '@/components/EmptyState';
import { Footer } from '@/components/Layout';
import { Avatar, AVATAR_COLORS, ItemPreview, RARITY_COLOR } from '@/features/avatar/Avatar';
import { lookFromProfile, type Item, type Profile } from '@/lib/types';
import { useCatalog, useInventory } from '@/features/shop/ShopPage';
import { shortDate } from '@/lib/format';
import type { Database } from '@/lib/database.types';

type Tab = 'clothes' | 'backgrounds' | 'medals';
const SLOT_COLUMN: Record<string, keyof Profile> = {
  head: 'equipped_head', face: 'equipped_face', body: 'equipped_body', background: 'equipped_background', medal: 'equipped_medal',
};

export function MyStuffPage() {
  const { slot } = useParams();
  const tab: Tab = slot === 'backgrounds' ? 'backgrounds' : slot === 'medals' ? 'medals' : 'clothes';
  const me = useMe();
  const { refreshProfile } = useAuth();
  const catalog = useCatalog();
  const inv = useInventory();
  const [busy, setBusy] = useState(false);

  async function equip(item: Item | null, slotName: string) {
    setBusy(true);
    const col = SLOT_COLUMN[slotName]!;
    const current = me[col];
    const value = item && current !== item.id ? item.id : null;
    const patch = { [col]: value } as Database['public']['Tables']['ce_profiles']['Update'];
    const { error } = await supabase.from('ce_profiles').update(patch).eq('id', me.id);
    setBusy(false);
    if (error) return toast(friendlyError(error), 'error');
    await refreshProfile();
  }

  async function setColor(c: string) {
    const { error } = await supabase.from('ce_profiles').update({ avatar_color: c }).eq('id', me.id);
    if (error) return toast(friendlyError(error), 'error');
    await refreshProfile();
  }

  if (catalog.isLoading || inv.isLoading) return <PageLoader />;
  const all = catalog.data!.items;
  const owned = inv.data!;
  const slots = tab === 'clothes' ? ['head'] : tab === 'backgrounds' ? ['background'] : ['medal'];
  const show = all.filter((i) => slots.includes(i.slot));
  const ownedCount = show.filter((i) => owned.has(i.id)).length;

  return (
    <div>
      <h1 className="text-4xl font-bold sm:text-5xl">My Stuff</h1>
      <div className="mt-6 grid gap-8 lg:grid-cols-[300px_1fr]">
        <aside className="flex flex-col items-center gap-4 lg:sticky lg:top-6 lg:self-start">
          <Avatar look={lookFromProfile(me)} size={220} ring showMedal />
          <p className="text-2xl font-bold">{me.display_name}</p>
          <div className="flex flex-wrap justify-center gap-2" role="radiogroup" aria-label="Body color">
            {AVATAR_COLORS.map((c) => (
              <button key={c} role="radio" aria-checked={me.avatar_color === c} aria-label={`Color ${c}`} onClick={() => setColor(c)} className={clsx('h-8 w-8 rounded-full border transition', me.avatar_color === c ? 'scale-110 border-white' : 'border-transparent')} style={{ background: c }} />
            ))}
          </div>
          <p className="text-sm text-white/60">Tap an item to equip it. Tap again to take it off.</p>
        </aside>
        <div>
          <nav className="flex gap-2" aria-label="My stuff sections">
            {(['clothes', 'backgrounds', 'medals'] as const).map((t) => (
              <NavLink key={t} to={`/stuff/${t}`} className={() => clsx('btn btn-sm border-2 capitalize', tab === t ? 'border-cs-soft bg-cs/40' : 'border-white/20')}>{t}</NavLink>
            ))}
            <span className="ml-auto self-center text-sm text-white/60">{ownedCount} / {show.length} collected</span>
          </nav>
          {slots.map((s) => {
            const list = show.filter((i) => i.slot === s);
            const mine = list.filter((i) => owned.has(i.id));
            return (
              <section key={s} className="mt-6">
                {slots.length > 1 && <h2 className="mb-3 text-xl font-bold capitalize">{s === 'body' ? 'Outfits & gear' : s === 'head' ? 'Hats' : 'Face'}</h2>}
                {mine.length === 0 && tab !== 'medals' ? (
                  <EmptyState className="min-h-24">None yet. Items you buy in the <Link className="nav-link ml-1" to="/shop">shop</Link> show up here.</EmptyState>
                ) : (
                  <div className="grid grid-cols-3 gap-3 sm:grid-cols-4 xl:grid-cols-6">
                    {(tab === 'medals' ? list : mine).map((i) => {
                      const has = owned.has(i.id);
                      const equipped = me[SLOT_COLUMN[i.slot]!] === i.id;
                      return (
                        <button
                          key={i.id}
                          disabled={!has || busy}
                          onClick={() => equip(i, i.slot)}
                          className={clsx('flex flex-col items-center rounded-xl border bg-black/50 p-2 text-center transition', equipped ? 'border-white bg-cs/30' : 'border-white/10 hover:border-white/40', !has && 'opacity-30 grayscale')}
                          title={i.description}
                          aria-pressed={equipped}
                        >
                          <ItemPreview itemId={i.id} slot={i.slot} size={80} baseColor={me.avatar_color} />
                          <span className="mt-1 text-sm font-bold leading-tight">{i.name}</span>
                          <span className="text-[11px] capitalize" style={{ color: RARITY_COLOR[i.rarity] }}>{i.rarity}</span>
                          {tab === 'medals' && <span className="text-[11px] text-white/60">{has ? `Earned ${shortDate(owned.get(i.id)!.first_acquired_at)}` : i.description}</span>}
                          {equipped && <span className="mt-1 rounded-full bg-white px-2 text-[10px] font-bold text-black">EQUIPPED</span>}
                          {(owned.get(i.id)?.quantity ?? 0) > 1 && <span className="text-[10px] text-white/50">×{owned.get(i.id)!.quantity}</span>}
                        </button>
                      );
                    })}
                  </div>
                )}
              </section>
            );
          })}
        </div>
      </div>
      <Footer />
    </div>
  );
}
