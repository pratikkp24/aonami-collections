/**
 * Aonami design tokens — the single source of truth for the web app.
 * Derived verbatim from `aonami-design-system.md` (§3 color, §4 type, §5 layout).
 * No component may hardcode a hex / font-size / spacing value; everything flows from here
 * (mirrored into CSS variables in index.css and into the Tailwind theme).
 *
 * The raw-literal lint (scripts/check-no-raw-literals.mjs) excludes this directory — this is
 * the ONE place literal values are allowed to live.
 */

export const colors = {
  // Brand
  blue: '#0E32E8',
  indigo: '#043EDB',
  lightBlue: '#8FA7FF',
  lavender: '#8A9BEF',
  glowSoft: 'rgba(14,50,232,0.18)',
  glowFaint: 'rgba(14,50,232,0.08)',
  // Neutrals
  white: '#FFFFFF',
  cloud: '#F4F4F6',
  pill: '#E8E8EA',
  line: '#C9CBD2',
  muted: '#6B7280',
  softBlack: '#111217',
  ink: '#090A0F',
  // Status
  success: '#16A34A',
  successBg: '#E7F6EC',
  warning: '#B45309',
  warningBg: '#FEF3C7',
  error: '#DC2626',
  errorBg: '#FCEAEA',
} as const;

export const fonts = {
  display: "'Khand', 'Manrope', sans-serif",
  body: "'Manrope', system-ui, sans-serif",
  mono: "'JetBrains Mono', ui-monospace, monospace",
} as const;

export const radii = {
  sm: '4px',
  control: '12px',
  card: '18px',
  modal: '22px',
  pill: '999px',
} as const;

// 4px base grid (§5).
export const space = {
  1: '4px',
  2: '8px',
  3: '12px',
  4: '16px',
  6: '24px',
  8: '32px',
} as const;

/** Chart palette built from brand tokens — recharts consumes these (no literals in charts). */
export const chartColors = [
  colors.blue,
  colors.lightBlue,
  colors.success,
  colors.warning,
  colors.error,
  colors.lavender,
] as const;

/** Bucket → status color mapping for chips/dots. */
export const bucketTone: Record<string, 'blue' | 'success' | 'warning' | 'error' | 'grey'> = {
  self_cure: 'success',
  low: 'success',
  medium: 'warning',
  high: 'error',
  willful: 'error',
};
