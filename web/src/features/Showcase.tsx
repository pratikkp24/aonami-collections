/** Token showcase (build-order checkpoint 2) — proves the design-system layer renders. */
import { Chip, Eyebrow, KpiCard, StatusDot } from '../components/primitives';
import { colors } from '../design/tokens';

const SWATCHES: { name: string; value: string }[] = Object.entries(colors).map(([name, value]) => ({
  name,
  value,
}));

export function Showcase() {
  return (
    <div className="flex flex-col gap-6">
      <div>
        <Eyebrow>Design system</Eyebrow>
        <h1 className="h-page mt-1 text-ink">Aonami token showcase</h1>
      </div>

      <div className="card">
        <Eyebrow muted>Color</Eyebrow>
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
          {SWATCHES.map((s) => (
            <div key={s.name}>
              <div
                className="h-12 rounded-control border border-line"
                style={{ background: s.value }}
              />
              <div className="mono mt-1 text-mini text-muted">{s.name}</div>
            </div>
          ))}
        </div>
      </div>

      <div className="card flex flex-col gap-4">
        <Eyebrow muted>Type</Eyebrow>
        <div className="kpi-num text-ink">42,318</div>
        <div className="h-page text-ink">Page title — Khand 28</div>
        <div className="h-card text-ink">CARD TITLE — KHAND 18</div>
        <div className="text-body text-ink">Body — Manrope 14. Calm, instructive.</div>
        <div className="mono text-sub text-muted">mono · +91 98****3210 · ₹12,34,567</div>
      </div>

      <div className="card flex flex-wrap items-center gap-3">
        <Eyebrow muted>Components</Eyebrow>
        <div className="flex w-full flex-wrap items-center gap-2">
          <button className="btn btn-primary">Primary →</button>
          <button className="btn btn-blue">Branded →</button>
          <button className="btn btn-outline">Outline</button>
          <button className="btn btn-ghost">Ghost</button>
          <button className="btn btn-danger">Danger</button>
        </div>
        <div className="flex w-full flex-wrap items-center gap-2">
          <Chip tone="blue">Live</Chip>
          <Chip tone="success">Clean</Chip>
          <Chip tone="warning">Watch</Chip>
          <Chip tone="error">Flagged</Chip>
          <Chip tone="grey">Neutral</Chip>
        </div>
        <div className="flex w-full flex-wrap items-center gap-4">
          <span className="inline-flex items-center gap-2 text-sub">
            <StatusDot tone="blue" /> blue
          </span>
          <span className="inline-flex items-center gap-2 text-sub">
            <StatusDot tone="success" /> green
          </span>
          <span className="inline-flex items-center gap-2 text-sub">
            <StatusDot tone="warning" /> amber
          </span>
          <span className="inline-flex items-center gap-2 text-sub">
            <StatusDot tone="error" /> red
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KpiCard label="Active vehicles" value={<span className="mono">42</span>} live />
        <KpiCard label="Resolution" value={<span className="mono">47%</span>} sub="↑ vs last week" />
        <KpiCard label="Outstanding" value={<span className="mono">₹1.1Cr</span>} />
      </div>
    </div>
  );
}
