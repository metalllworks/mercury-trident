/**
 * The purple/blue light-wave background from the mockups.
 * Pure CSS + one blurred SVG ribbon, fixed behind the app.
 */
export function Aurora({ intensity = 1 }: { intensity?: number }) {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-black">
      <svg className="absolute inset-0 h-full w-full" viewBox="0 0 1600 1000" preserveAspectRatio="xMidYMid slice" style={{ opacity: intensity }}>
        <defs>
          <linearGradient id="aur-a" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#1e3fae" stopOpacity="0.0" />
            <stop offset="0.25" stopColor="#3b2bb8" stopOpacity="0.55" />
            <stop offset="0.6" stopColor="#e2361f" stopOpacity="0.85" />
            <stop offset="0.8" stopColor="#c48bff" stopOpacity="0.75" />
            <stop offset="1" stopColor="#6a3cff" stopOpacity="0.7" />
          </linearGradient>
          <filter id="aur-blur" x="-20%" y="-50%" width="140%" height="200%">
            <feGaussianBlur stdDeviation="55" />
          </filter>
          <filter id="aur-blur-sm" x="-20%" y="-50%" width="140%" height="200%">
            <feGaussianBlur stdDeviation="22" />
          </filter>
        </defs>
        <path
          d="M-100 760 C 200 820, 420 720, 640 560 S 1080 260, 1300 300 S 1600 420, 1750 380 L 1750 520 C 1560 560, 1420 470, 1260 480 S 900 640, 700 760 S 260 940, -100 900 Z"
          fill="url(#aur-a)"
          filter="url(#aur-blur)"
        />
        <path
          d="M200 820 C 480 760, 640 640, 860 520 S 1240 300, 1420 330"
          fill="none"
          stroke="#ff9b7e"
          strokeOpacity="0.35"
          strokeWidth="40"
          filter="url(#aur-blur-sm)"
        />
      </svg>
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_top_left,rgba(0,0,0,0.85),transparent_55%)]" />
    </div>
  );
}
