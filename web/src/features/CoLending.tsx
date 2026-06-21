import { Chip, Eyebrow, KpiCard } from '../components/primitives';
import { inr, pct } from '../lib/format';
import { BackendNote, PageHeader } from './phaseKit';

// Phase 2A-addendum — Co-lending dual-NPA + FLDG. Real console UI; representative data until the
// co-lending tables + per-partner day-end classification land.

const ARRANGEMENTS = [
  { partner: 'Union Bank', split: '80 / 20', book: 42000000, fldgCap: 0.05, fldgUsed: 0.031 },
  { partner: 'HDFC Bank', split: '75 / 25', book: 28500000, fldgCap: 0.05, fldgUsed: 0.047 },
];

const DUAL = [
  { acc: 'AC-2026203', partner: 'Union Bank', bankClass: 'sma_2', nbfcClass: 'npa', diverged: true },
  { acc: 'AC-2026512', partner: 'HDFC Bank', bankClass: 'sma_1', nbfcClass: 'sma_1', diverged: false },
  { acc: 'AC-2026341', partner: 'Union Bank', bankClass: 'sma_0', nbfcClass: 'sma_1', diverged: true },
];

export function CoLending() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Co-lending"
        title="Co-lending & FLDG"
        intro="Support bank–NBFC co-lending and FLDG arrangements (table-stakes under the RBI Digital Lending Directions). Each partner may classify the same exposure on a different NPA timeline — tracked per partner alongside the borrower rollup — with recovery splits reconciled and FLDG cap utilisation monitored."
      />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <KpiCard label="Co-lent book" value={inr(70500000)} sub="2 partners" />
        <KpiCard label="Divergent classifications" value="2" sub="bank vs NBFC view" />
        <KpiCard label="FLDG used — HDFC" value="4.7%" sub="cap 5.0%" live />
        <KpiCard label="Recovery split (MTD)" value={inr(2310000)} sub="partner share settled" />
      </div>

      <div className="card-flat">
        <div className="px-6 pt-6">
          <Eyebrow muted>Arrangements & FLDG utilisation</Eyebrow>
        </div>
        <table className="tbl mt-3">
          <thead>
            <tr>
              <th>Partner</th>
              <th>Split (bank / NBFC)</th>
              <th className="right">Co-lent book</th>
              <th className="right">FLDG cap</th>
              <th className="right">FLDG used</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {ARRANGEMENTS.map((a) => {
              const near = a.fldgUsed / a.fldgCap > 0.9;
              return (
                <tr key={a.partner}>
                  <td className="text-ink">{a.partner}</td>
                  <td className="mono text-sub text-muted">{a.split}</td>
                  <td className="right mono">{inr(a.book)}</td>
                  <td className="right mono">{pct(a.fldgCap, 1)}</td>
                  <td className="right mono text-ink">{pct(a.fldgUsed, 1)}</td>
                  <td>
                    <Chip tone={near ? 'warning' : 'success'}>{near ? 'Near cap' : 'Within cap'}</Chip>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="card-flat">
        <div className="px-6 pt-6">
          <Eyebrow muted>Dual classification — divergence is expected, not collapsed</Eyebrow>
        </div>
        <table className="tbl mt-3">
          <thead>
            <tr>
              <th>Account</th>
              <th>Partner</th>
              <th>Bank view</th>
              <th>NBFC view</th>
              <th>Divergence</th>
            </tr>
          </thead>
          <tbody>
            {DUAL.map((d) => (
              <tr key={d.acc}>
                <td className="mono text-ink">{d.acc}</td>
                <td className="text-sub text-muted">{d.partner}</td>
                <td>
                  <Chip tone="grey">{d.bankClass.toUpperCase()}</Chip>
                </td>
                <td>
                  <Chip tone="grey">{d.nbfcClass.toUpperCase()}</Chip>
                </td>
                <td>
                  <Chip tone={d.diverged ? 'warning' : 'success'}>{d.diverged ? 'Diverged' : 'Aligned'}</Chip>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <BackendNote
        promptPath="files_coll/phase2a_addendum_colending_fldg_prompt.md"
        hints={[
          'Extend 2A: co_lending_arrangements, partner_exposures, fldg_ledger; per-partner classification columns.',
          'Day-end job (app/services/dayend.py) computes EACH partner’s NPA view — keep divergence representable.',
          'Recovery reconciliation splits payments by arrangement %, audited via app/services/audit.py.',
          'FLDG cap breach raises a flag/alert; surface here and in the compliance monitor.',
          'Reporting (2B reports) gains a per-partner regulatory pack.',
        ]}
      />
    </div>
  );
}
