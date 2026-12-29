"use client";

interface BrandEmblemProps {
  size?: number;
}

/**
 * Custom SabiStock Swiss Neo-Brutalist architectural "S" monogram:
 * Two interlocking precision-chamfered slabs (Electric Cobalt + Signal Yellow)
 * on deep ink with a crisp white registration notch.
 */
export function BrandEmblem({ size = 40 }: BrandEmblemProps) {
  return (
    <span
      className="brand-mark"
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 512 512"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        <rect width="512" height="512" fill="#0B0F19" />
        <polygon
          points="96,92 368,92 416,140 416,176 182,176 182,216 312,216 312,296 96,296"
          fill="#2553FF"
        />
        <polygon
          points="332,216 416,216 416,420 144,420 96,372 96,336 332,336"
          fill="#FFD43B"
        />
        <rect x="332" y="216" width="84" height="38" fill="#FFFFFF" />
      </svg>
    </span>
  );
}

interface BrandLockupProps {
  showTagline?: boolean;
  size?: number;
  inverted?: boolean;
}

export function BrandLockup({
  showTagline = false,
  size = 40,
  inverted = false,
}: BrandLockupProps) {
  return (
    <span
      className={
        inverted ? "brand-lockup brand-lockup--inverted" : "brand-lockup"
      }
    >
      <BrandEmblem size={size} />
      <span className="brand-text">
        <span className="brand-wordmark">
          <span>Sabi</span>
          <span className="brand-wordmark-accent">Stock</span>
        </span>
        {showTagline ? (
          <span className="brand-tagline">SHOP LEDGER · AI RESTOCK</span>
        ) : null}
      </span>
    </span>
  );
}
