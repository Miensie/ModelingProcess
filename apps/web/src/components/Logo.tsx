/** Marque : le granulé en coupe, ses isothermes et le quart retiré. */
export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <span className="flex items-center gap-2 font-display text-base font-semibold">
      <svg viewBox="0 0 24 24" aria-hidden="true" className="size-6 text-primary">
        <path d="M12 2a10 10 0 1 0 10 10H12Z" fill="currentColor" />
        <path
          d="M15.5 2.6A10 10 0 0 1 21.4 8.5H15.5Z"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinejoin="round"
        />
        <path
          d="M12 7a5 5 0 1 0 5 5"
          fill="none"
          stroke="var(--bg)"
          strokeWidth="1.4"
        />
      </svg>
      {/* compact : le nom reste lu, mais laisse la place aux boutons sur téléphone. */}
      <span className={compact ? "sr-only sm:not-sr-only" : undefined}>Matprocess</span>
    </span>
  );
}
