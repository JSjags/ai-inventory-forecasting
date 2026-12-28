"use client";

interface BrandEmblemProps {
  size?: number;
}

/**
 * Custom SabiStock geometric Neo-Brutalist mark:
 * Isometric stock crate + Signal Yellow upward forecast bolt.
 */
export function BrandEmblem({ size = 38 }: BrandEmblemProps) {
  return (
    <span
      className="brand-mark"
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 64 64"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        <rect width="64" height="64" fill="#2553FF" />
        {/* Hard shadow under crate */}
        <polygon points="35,14 54,23 54,45 35,54 16,45 16,23" fill="#0B0F19" />
        {/* Crate lid + left/right faces */}
        <polygon
          points="32,11 51,20 32,29 13,20"
          fill="#FFFFFF"
          stroke="#0B0F19"
          strokeWidth="2.8"
          strokeLinejoin="round"
        />
        <polygon
          points="13,20 32,29 32,51 13,42"
          fill="#EFE8D9"
          stroke="#0B0F19"
          strokeWidth="2.8"
          strokeLinejoin="round"
        />
        <polygon
          points="51,20 32,29 32,51 51,42"
          fill="#FFFFFF"
          stroke="#0B0F19"
          strokeWidth="2.8"
          strokeLinejoin="round"
        />
        {/* Signal Yellow forecast bolt */}
        <polygon
          points="37,19 23,36 32,36 28,50 45,30 35,30"
          fill="#FFD43B"
          stroke="#0B0F19"
          strokeWidth="2.6"
          strokeLinejoin="round"
        />
      </svg>
    </span>
  );
}

interface BrandLockupProps {
  showTagline?: boolean;
  size?: number;
}

export function BrandLockup({
  showTagline = false,
  size = 38,
}: BrandLockupProps) {
  return (
    <span className="brand-lockup">
      <BrandEmblem size={size} />
      <span className="brand-text">
        <span className="brand-wordmark">
          <span>Sabi</span>
          <span className="brand-wordmark-accent">Stock</span>
        </span>
        {showTagline ? (
          <span className="brand-tagline">AI SHOP RESTOCK</span>
        ) : null}
      </span>
    </span>
  );
}
