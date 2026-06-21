import { useEffect, useState } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import { Icon, type IconName } from './Icon';

const NAV: { to: string; label: string; icon: IconName }[] = [
  { to: '/', label: 'Dashboard', icon: 'dashboard' },
  { to: '/flow', label: 'Flow analytics', icon: 'activity' },
  { to: '/accounts', label: 'Accounts', icon: 'users' },
  { to: '/strategy', label: 'Strategy', icon: 'sliders' },
  { to: '/compliance', label: 'Compliance & audit', icon: 'shield' },
  { to: '/connectors', label: 'Connectors', icon: 'refresh' },
  { to: '/comms', label: 'Comms & campaigns', icon: 'message' },
  { to: '/insights', label: 'Models & insights', icon: 'activity' },
  { to: '/agency', label: 'Agency & field ops', icon: 'phone' },
  { to: '/settlement', label: 'Settlement & fees', icon: 'check' },
  { to: '/co-lending', label: 'Co-lending & FLDG', icon: 'refresh' },
  { to: '/early-warning', label: 'Early warning', icon: 'alert' },
  { to: '/what-if', label: 'What-if simulator', icon: 'activity' },
  { to: '/legal', label: 'Legal cases', icon: 'clock' },
  { to: '/portal', label: 'Borrower portal', icon: 'eye' },
];

function Clock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <span className="chip chip-grey mono">
      <span className="live-dot live-dot-pulse" />
      {now.toLocaleTimeString('en-IN', { hour12: false })} IST
    </span>
  );
}

export function Shell() {
  return (
    <div className="app-shell">
      {/* Sidebar */}
      <aside className="sticky top-0 flex h-screen flex-col border-r border-line bg-white">
        <div className="flex items-center gap-3 px-6 py-5">
          <img src="/aonami-mark.svg" alt="Aonami" className="h-8 w-8" />
          <div>
            <div className="font-display text-lead leading-none text-ink">Collections</div>
            <div className="eyebrow-muted mt-1">By Aonami</div>
          </div>
        </div>
        <nav className="mt-2 flex flex-col gap-1 overflow-y-auto px-3">
          {NAV.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-control px-3 py-2 text-sub font-medium transition-colors ${
                  isActive ? 'bg-cloud text-blue' : 'text-muted hover:bg-cloud hover:text-ink'
                }`
              }
            >
              <Icon name={n.icon} size={18} />
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto px-6 py-4 text-mini text-muted">
          Trust nothing. Verify everything.
        </div>
      </aside>

      {/* Main */}
      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-10 flex h-16 items-center justify-between border-b border-line bg-cloud px-8">
          <div className="eyebrow-muted">Aarambh Finance · Recovery desk</div>
          <div className="flex items-center gap-3">
            <Clock />
            <button className="btn-icon btn btn-ghost" aria-label="Notifications">
              <Icon name="bell" size={18} />
            </button>
          </div>
        </header>
        <main className="min-w-0 flex-1 px-8 py-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
