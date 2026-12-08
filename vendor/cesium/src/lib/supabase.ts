import { createClient } from '@supabase/supabase-js';
import type { Database } from './database.types';

// Cesium lives inside Cinnabar: same Supabase project, and the same saved session as the Cinnabar pages
// (storageKey matches web/lib/cinnabar.js), so signing in to Cinnabar signs you in here.
// The publishable key is public by design; data is protected by row-level security (db/cesium.sql).
const DEFAULT_URL = 'https://ncjpqruadnkcgaenjemb.supabase.co';
const DEFAULT_KEY = 'sb_publishable_dB0JgO6O0hojC2V2i2GV5A_cPYqLJ7G';

const url = (import.meta.env.VITE_SUPABASE_URL as string | undefined) || DEFAULT_URL;
const key = (import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined) || DEFAULT_KEY;

export const supabaseConfigured = Boolean(url && key && !url.includes('YOUR-PROJECT'));

export const supabase = createClient<Database>(url, key, {
  auth: {
    persistSession: true,
    autoRefreshToken: true,
    storageKey: 'cinnabar-auth',
    detectSessionInUrl: false,
  },
  realtime: {
    params: { eventsPerSecond: 20 },
  },
});
