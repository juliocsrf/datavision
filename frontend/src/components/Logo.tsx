// Símbolo da marca: 3 lâminas (quadrados vazados deslocados na diagonal).
export function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg viewBox="0 0 82 82" width={size} height={size} aria-hidden className="text-foreground">
      <rect x="2" y="2" width="58" height="58" rx="4" fill="none" stroke="currentColor" strokeWidth="4" opacity="0.28" />
      <rect x="14" y="14" width="58" height="58" rx="4" fill="none" stroke="currentColor" strokeWidth="4" opacity="0.58" />
      <rect x="22" y="22" width="58" height="58" rx="4" fill="none" stroke="currentColor" strokeWidth="4" />
    </svg>
  );
}

export function Logo() {
  return (
    <div className="flex select-none items-center gap-2.5">
      <Mark size={28} />
      <span className="flex flex-col text-xs font-semibold uppercase leading-none tracking-[-0.02em]">
        <span className="text-foreground">DATA</span>
        <span className="mt-0.5 text-primary">VISION</span>
      </span>
    </div>
  );
}
