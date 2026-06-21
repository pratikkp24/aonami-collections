/**
 * Tailwind theme = the Aonami token layer. Utility classes (bg-cloud, text-ink, border-line,
 * rounded-card, …) resolve to the CSS variables defined in src/index.css, which mirror
 * src/design/tokens.ts. Component code uses these utilities — never raw values.
 */
var config = {
    content: ['./index.html', './src/**/*.{ts,tsx}'],
    theme: {
        extend: {
            colors: {
                blue: 'var(--blue)',
                indigo: 'var(--indigo)',
                'light-blue': 'var(--light-blue)',
                lavender: 'var(--lavender)',
                white: 'var(--white)',
                cloud: 'var(--cloud)',
                pill: 'var(--pill)',
                line: 'var(--line)',
                muted: 'var(--muted)',
                'soft-black': 'var(--soft-black)',
                ink: 'var(--ink)',
                success: 'var(--success)',
                'success-bg': 'var(--success-bg)',
                warning: 'var(--warning)',
                'warning-bg': 'var(--warning-bg)',
                error: 'var(--error)',
                'error-bg': 'var(--error-bg)',
            },
            fontFamily: {
                display: ['Khand', 'Manrope', 'sans-serif'],
                body: ['Manrope', 'system-ui', 'sans-serif'],
                mono: ['JetBrains Mono', 'ui-monospace', 'monospace'],
            },
            // Named sizes from the type scale (§4) — components use these, never arbitrary px.
            fontSize: {
                mini: ['11px', '1'],
                meta: ['12px', '1.2'],
                sub: ['13px', '1.45'],
                cell: ['13.5px', '1.4'],
                body: ['14px', '1.45'],
                lead: ['18px', '1.55'],
            },
            borderRadius: {
                sm: '4px',
                control: '12px',
                card: '18px',
                modal: '22px',
            },
            spacing: {
                '1': '4px',
                '2': '8px',
                '3': '12px',
                '4': '16px',
                '6': '24px',
                '8': '32px',
            },
        },
    },
    plugins: [],
};
export default config;
