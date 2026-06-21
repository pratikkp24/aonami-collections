import type { Config } from 'tailwindcss';
/**
 * Tailwind theme = the Aonami token layer. Utility classes (bg-cloud, text-ink, border-line,
 * rounded-card, …) resolve to the CSS variables defined in src/index.css, which mirror
 * src/design/tokens.ts. Component code uses these utilities — never raw values.
 */
declare const config: Config;
export default config;
