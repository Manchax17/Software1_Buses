type BrandLogoProps = {
  variant?: "navy" | "white";
  showAdmin?: boolean;
  className?: string;
};

export function BrandLogo({
  variant = "navy",
  showAdmin = false,
  className = "",
}: BrandLogoProps) {
  const isWhite = variant === "white";
  const textColor = isWhite ? "text-white" : "text-navy-900";
  const markColor = isWhite ? "text-white" : "text-navy-900";
  const dashColor = isWhite ? "text-navy-900" : "text-white";

  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <svg
        viewBox="0 0 64 42"
        aria-hidden="true"
        className={`h-9 w-14 shrink-0 ${markColor}`}
        fill="none"
      >
        <path
          d="M2 37C18 33 33 21 42 3h10C43 26 25 38 6 40L2 37Z"
          fill="currentColor"
        />
        <path
          d="M18 39c15-5 28-16 37-33h8C54 27 38 39 22 41l-4-2Z"
          fill="currentColor"
          opacity="0.9"
        />
        <g className={dashColor} fill="currentColor">
          <path d="M14 34.5 18 36l2-1.2-4-1.3-2 1Z" />
          <path d="m22 30.5 4 1.3 2-1.7-4.7-1.2-1.3 1.6Z" />
          <path d="m30.5 25 4.2 1.2 2-2.1-5-1-1.2 1.9Z" />
          <path d="m39 18.4 4.2 1 2-2.5-5.2-.7-1 2.2Z" />
          <path d="m47 11.2 4 .7 1.8-3-5-.2-.8 2.5Z" />
        </g>
      </svg>
      <span className={`flex items-baseline gap-2 ${textColor}`}>
        <span className="font-display text-[1.35rem] font-bold leading-none tracking-tight">
          TransPamplona
        </span>
        {showAdmin && (
          <>
            <span
              className={`h-5 w-px ${isWhite ? "bg-white/30" : "bg-navy-900/20"}`}
              aria-hidden="true"
            />
            <span className="font-display text-[1.05rem] font-semibold leading-none">
              Admin
            </span>
          </>
        )}
      </span>
    </span>
  );
}
