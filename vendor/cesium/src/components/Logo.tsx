/** The Cesium "C" mark from the mockups: a white C with a purple outline and a © badge. */
export function Logo({ size = 120, withCopyright = true }: { size?: number; withCopyright?: boolean }) {
  return (
    <span className="relative inline-block" style={{ width: size, height: size }} aria-label="Cinnabar">
      <svg viewBox="0 0 120 120" width={size} height={size} aria-hidden>
        <text
          x="58"
          y="104"
          textAnchor="middle"
          fontFamily="'Mercury Sans', 'Figtree', Arial, sans-serif"
          fontWeight={700}
          fontSize={132}
          fill="#ffffff"
          stroke="#e2361f"
          strokeWidth={6}
          strokeLinejoin="round"
          paintOrder="stroke"
        >
          C
        </text>
      </svg>
      {withCopyright && (
        <svg viewBox="0 0 24 24" className="absolute" style={{ width: size * 0.22, height: size * 0.22, right: -size * 0.08, top: -size * 0.02 }} aria-hidden>
          <circle cx="12" cy="12" r="10" fill="none" stroke="#fff" strokeWidth="2" />
          <path d="M15.5 9.2A4 4 0 1 0 15.5 14.8" fill="none" stroke="#fff" strokeWidth="2" />
        </svg>
      )}
    </span>
  );
}

export function Wordmark({ className = '' }: { className?: string }) {
  return <span className={`font-bold tracking-tight ${className}`}>Play</span>;
}
