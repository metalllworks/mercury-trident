import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { viteSingleFile } from 'vite-plugin-singlefile';
import { fileURLToPath, URL } from 'node:url';
import { copyFileSync } from 'node:fs';
import { resolve } from 'node:path';

/**
 * Static hosts without rewrite rules (Wasmer Edge, GitHub Pages…) serve 404.html for unknown paths.
 * Making it a copy of index.html lets deep links like /classes/abc or /reset-password load the app.
 */
const spaFallback = () => ({
  name: 'cesium-spa-fallback',
  apply: 'build' as const,
  closeBundle() {
    const out = fileURLToPath(new URL('./dist', import.meta.url));
    copyFileSync(resolve(out, 'index.html'), resolve(out, '404.html'));
  },
});

export default defineConfig({
  // Single-file build: all JS/CSS/fonts are inlined into dist/index.html, so the site works from any
  // folder, any static host (Wasmer, Netlify, GitHub Pages…) and even when opened straight from disk.
  plugins: [react(), tailwindcss(), viteSingleFile(), spaFallback()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: { port: 3000, host: '127.0.0.1' },
  preview: { port: 3000, host: '127.0.0.1' },
  build: {
    target: 'es2022',
    sourcemap: false,
    chunkSizeWarningLimit: 4000,
  },
});
