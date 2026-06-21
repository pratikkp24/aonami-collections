// Shared header + backend-note used by the roadmap phase consoles. These pages render real,
// interactive UI on representative in-file data so the full platform is demoable now. The data is
// the only placeholder — each page's BackendNote names the exact hooks/endpoints a dev wires in to
// make it live (the backend for these phases is specified in Downloads/files_coll/<phase>_prompt.md).
import type { ReactNode } from 'react';
import { Eyebrow } from '../components/primitives';

export function PageHeader({
  eyebrow,
  title,
  intro,
  actions,
}: {
  eyebrow: string;
  title: string;
  intro: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <Eyebrow>{eyebrow}</Eyebrow>
        <h1 className="h-page mt-1 text-ink">{title}</h1>
        <div className="mt-1 max-w-3xl text-sub text-muted">{intro}</div>
      </div>
      {actions}
    </div>
  );
}

export function BackendNote({ promptPath, hints }: { promptPath: string; hints: string[] }) {
  return (
    <details className="card-flat">
      <summary className="cursor-pointer px-6 py-4 text-sub text-muted">
        Data shown is representative · backend pickup notes for this screen
      </summary>
      <div className="px-6 pb-6">
        <ul className="flex flex-col gap-2">
          {hints.map((h) => (
            <li key={h} className="text-sub text-ink">
              · {h}
            </li>
          ))}
        </ul>
        <div className="mt-4 mono text-mini text-muted">Spec: {promptPath}</div>
      </div>
    </details>
  );
}
