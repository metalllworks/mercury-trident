import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import '@fontsource/figtree/latin-400.css';
import '@fontsource/figtree/latin-500.css';
import '@fontsource/figtree/latin-600.css';
import '@fontsource/figtree/latin-700.css';
import './styles/index.css';
import { App } from './App';
import { AuthProvider } from './auth/AuthProvider';
import { Toaster } from './components/toast';
import { supabaseConfigured } from './lib/supabase';
import { SetupNeeded } from './components/SetupNeeded';
import { getPrefs } from './lib/prefs';
import { fitToScreen } from './lib/fit';

if (getPrefs().reduceMotion) document.documentElement.classList.add('reduce-motion');
fitToScreen();

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 20_000,
      retry: (count, err) => {
        const code = (err as { code?: string })?.code;
        if (code === '42501' || code === 'PGRST116') return false;
        return count < 2;
      },
      refetchOnWindowFocus: true,
    },
  },
});

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {supabaseConfigured ? (
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <App />
          <Toaster />
        </AuthProvider>
      </QueryClientProvider>
    ) : (
      <SetupNeeded />
    )}
  </StrictMode>,
);
