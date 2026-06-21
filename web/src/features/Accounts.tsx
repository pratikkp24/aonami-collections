import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Icon } from '../components/Icon';
import { Chip, EmptyState, Eyebrow, ErrorBanner, Loading, StatusDot } from '../components/primitives';
import { useAccounts } from '../lib/api';
import {
  absDate,
  channelLabel,
  delinquencyLabel,
  delinquencyTone,
  dpdTone,
  inr,
  relDate,
  statusLabel,
  statusTone,
  titleCase,
  toneText,
} from '../lib/format';

const BUCKETS = ['', 'current', 'sma_0', 'sma_1', 'sma_2', 'npa'];
const STATUSES = ['', 'active', 'promise_to_pay', 'partially_paid', 'paid', 'in_legal'];

export function Accounts() {
  const navigate = useNavigate();
  const [bucket, setBucket] = useState('');
  const [status, setStatus] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);

  const { data, isLoading, error } = useAccounts({
    delinquency_bucket: bucket || undefined,
    status: status || undefined,
    search: search || undefined,
    page,
    page_size: 25,
  });

  return (
    <div className="flex flex-col gap-4">
      <div>
        <Eyebrow>Loan book</Eyebrow>
        <h1 className="h-page mt-1 text-ink">
          Accounts{data ? ` · ${data.total}` : ''}
        </h1>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2">
        {BUCKETS.map((b) => (
          <button
            key={b || 'all'}
            className={`chip-btn ${bucket === b ? 'active' : ''}`}
            onClick={() => {
              setBucket(b);
              setPage(1);
            }}
          >
            {b ? delinquencyLabel(b as never) : 'All buckets'}
          </button>
        ))}
        <div className="relative ml-auto w-64">
          <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted">
            <Icon name="search" size={16} />
          </span>
          <input
            className="search pl-9"
            placeholder="Search account id…"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        {STATUSES.map((s) => (
          <button
            key={s || 'any'}
            className={`chip-btn ${status === s ? 'active' : ''}`}
            onClick={() => {
              setStatus(s);
              setPage(1);
            }}
          >
            {s ? statusLabel(s as never) : 'Any status'}
          </button>
        ))}
      </div>

      {isLoading && <Loading label="Loading accounts" />}
      {error && <ErrorBanner message={(error as Error).message} />}
      {data && data.items.length === 0 && (
        <EmptyState title="No accounts match" hint="Adjust the filters above." />
      )}

      {data && data.items.length > 0 && (
        <div className="card-flat">
          <table className="tbl">
            <thead>
              <tr>
                <th>Borrower</th>
                <th>Bucket</th>
                <th>Status</th>
                <th className="right">DPD</th>
                <th className="right">Outstanding</th>
                <th>Next action</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {data.items.map((a) => (
                <tr
                  key={a.account_id}
                  className="list-row"
                  onClick={() => navigate(`/accounts/${a.account_id}`)}
                >
                  <td>
                    <div className="font-medium text-ink">{a.borrower_name}</div>
                    <div className="mono text-mini text-muted">
                      {a.account_id} · {a.phone_e164}
                    </div>
                  </td>
                  <td>
                    <Chip tone={delinquencyTone(a.delinquency_bucket)}>
                      {delinquencyLabel(a.delinquency_bucket)}
                    </Chip>
                    <div className="mt-1 text-mini text-muted">{titleCase(a.product)}</div>
                  </td>
                  <td>
                    <span className="inline-flex items-center gap-2">
                      <StatusDot tone={statusTone(a.status)} />
                      <span className="text-sub text-ink">{statusLabel(a.status)}</span>
                    </span>
                  </td>
                  <td className="right">
                    <span className={`mono ${toneText(dpdTone(a.dpd))}`}>{a.dpd}</span>
                  </td>
                  <td className="right mono text-ink">{inr(a.outstanding)}</td>
                  <td>
                    {a.next_action_channel ? (
                      <div>
                        <div className="text-sub text-ink">{channelLabel(a.next_action_channel)}</div>
                        <div className="text-mini text-muted">{relDate(a.next_run_at) } · {absDate(a.next_run_at)}</div>
                      </div>
                    ) : (
                      <span className="text-sub text-muted">—</span>
                    )}
                  </td>
                  <td className="right text-muted">
                    <Icon name="chevronRight" size={16} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Pagination */}
      {data && data.total > data.page_size && (
        <div className="flex items-center justify-between text-sub text-muted">
          <span className="mono">
            Page {data.page} · {data.total} accounts
          </span>
          <div className="flex gap-2">
            <button
              className="btn btn-outline btn-sm"
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
            >
              Prev
            </button>
            <button
              className="btn btn-outline btn-sm"
              disabled={page * data.page_size >= data.total}
              onClick={() => setPage((p) => p + 1)}
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
