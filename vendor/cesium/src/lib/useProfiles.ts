import { useQuery } from '@tanstack/react-query';
import { supabase } from './supabase';
import type { AvatarLook } from './types';

export interface MiniProfile {
  id: string;
  display_name: string;
  role: string;
  look: AvatarLook;
}

/** Fetches display info for a set of users (RLS only returns classmates/teachers). */
export function useProfiles(ids: string[]) {
  const key = [...new Set(ids)].sort();
  return useQuery({
    queryKey: ['profiles-mini', key.join(',')],
    enabled: key.length > 0,
    staleTime: 60_000,
    queryFn: async () => {
      const map = new Map<string, MiniProfile>();
      for (let i = 0; i < key.length; i += 150) {
        const chunk = key.slice(i, i + 150);
        const { data, error } = await supabase
          .from('ce_profiles')
          .select('id, display_name, role, avatar_color, equipped_head, equipped_face, equipped_body, equipped_background, equipped_medal, photo')
          .in('id', chunk);
        if (error) throw error;
        for (const p of data) {
          map.set(p.id, {
            id: p.id,
            display_name: p.display_name,
            role: p.role,
            look: {
              color: p.avatar_color, head: p.equipped_head, face: p.equipped_face, body: p.equipped_body,
              background: p.equipped_background, medal: p.equipped_medal, photo: p.photo,
            },
          });
        }
      }
      return map;
    },
  });
}

export const UNKNOWN_LOOK: AvatarLook = { color: '#64748b', head: null, face: null, body: null, background: null };
