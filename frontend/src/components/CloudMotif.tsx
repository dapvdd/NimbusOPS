/**
 * Nimbus cloud brand marks and backdrop.
 *
 * NimbusMark: layered gradient cloud for navbar/login branding.
 * CloudBackdrop: decorative, pointer-events-none sky decoration rendered once
 * per page shell (AppShell main column, Login). Low opacity so it never
 * competes with interactive content.
 */

export function NimbusMark({ size = 28 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <defs>
        <linearGradient id="nimbus-cloud-gradient" x1="4" y1="8" x2="28" y2="26" gradientUnits="userSpaceOnUse">
          <stop stopColor="#38BDF8" />
          <stop offset="1" stopColor="#0284C7" />
        </linearGradient>
      </defs>
      {/* back layer: soft halo */}
      <circle cx="16" cy="17" r="13" fill="url(#nimbus-cloud-gradient)" opacity="0.18" />
      {/* mid layer: cloud body */}
      <path
        d="M9.5 24.5a5.5 5.5 0 0 1-.6-10.97 7.5 7.5 0 0 1 14.53-1.36A5.75 5.75 0 0 1 22.75 24.5H9.5Z"
        fill="url(#nimbus-cloud-gradient)"
      />
      {/* front layer: highlight */}
      <path
        d="M11 21.5a3.2 3.2 0 0 1 .35-6.38 4.6 4.6 0 0 1 8.9-.83 3.34 3.34 0 0 1 .4 6.6L11 21.5Z"
        fill="#F0F9FF"
        opacity="0.35"
      />
    </svg>
  );
}

export function CloudBackdrop() {
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden"
    >
      <svg
        className="absolute inset-0 h-full w-full"
        viewBox="0 0 1440 900"
        preserveAspectRatio="xMidYMin slice"
      >
        <defs>
          <radialGradient id="cloud-sky-glow" cx="50%" cy="-10%" r="70%">
            <stop stopColor="#BAE6FD" stopOpacity="0.55" />
            <stop offset="1" stopColor="#BAE6FD" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="cloud-fill" x1="0" y1="0" x2="0" y2="1">
            <stop stopColor="#7DD3FC" />
            <stop offset="1" stopColor="#38BDF8" />
          </linearGradient>
        </defs>
        <rect width="1440" height="900" fill="url(#cloud-sky-glow)" />
        <g fill="url(#cloud-fill)">
          <g opacity="0.10" transform="translate(-40 120) scale(1.4)">
            <ellipse cx="120" cy="60" rx="110" ry="42" />
            <ellipse cx="60" cy="80" rx="70" ry="30" />
            <ellipse cx="190" cy="82" rx="80" ry="28" />
          </g>
          <g opacity="0.07" transform="translate(1040 60) scale(1.8)">
            <ellipse cx="120" cy="60" rx="110" ry="42" />
            <ellipse cx="60" cy="80" rx="70" ry="30" />
            <ellipse cx="190" cy="82" rx="80" ry="28" />
          </g>
          <g opacity="0.06" transform="translate(240 520) scale(2.2)">
            <ellipse cx="120" cy="60" rx="110" ry="42" />
            <ellipse cx="60" cy="80" rx="70" ry="30" />
            <ellipse cx="190" cy="82" rx="80" ry="28" />
          </g>
          <g opacity="0.05" transform="translate(980 640) scale(2.6)">
            <ellipse cx="120" cy="60" rx="110" ry="42" />
            <ellipse cx="60" cy="80" rx="70" ry="30" />
            <ellipse cx="190" cy="82" rx="80" ry="28" />
          </g>
        </g>
      </svg>
    </div>
  );
}
