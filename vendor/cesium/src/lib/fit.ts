/**
 * Keeps Cesium's proportions identical on every desktop and laptop screen.
 *
 * The layout is designed on a 1600 x 1000 canvas. On landscape screens at least 1024px wide,
 * the whole app is zoomed so that canvas fits the window (height usually decides), which means
 * a 1366x768 laptop, a 1920x1080 monitor and a 2560x1440 monitor all show the same picture,
 * just bigger or smaller, with no page scrolling. Phones and portrait tablets keep the normal
 * responsive layout.
 */
export const DESIGN_W = 1600;
export const DESIGN_H = 1000;

export function fitToScreen() {
  const root = document.documentElement;
  const apply = () => {
    const w = window.innerWidth;
    const h = window.innerHeight;
    const fixed = w >= 1024 && w / h >= 1.15;
    const z = fixed ? Math.min(w / DESIGN_W, h / DESIGN_H) : 1;
    root.style.zoom = fixed ? String(z) : '';
    root.style.setProperty('--app-h', fixed ? `${h / z}px` : '100dvh');
    root.dataset.fit = fixed ? 'fixed' : 'fluid';
  };
  apply();
  window.addEventListener('resize', apply);
  window.visualViewport?.addEventListener('resize', apply);
}
