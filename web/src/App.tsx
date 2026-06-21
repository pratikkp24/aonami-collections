import { lazy, Suspense } from 'react';
import { BrowserRouter, Route, Routes } from 'react-router-dom';
import { Shell } from './components/Shell';
import { Loading } from './components/primitives';
import { Accounts } from './features/Accounts';
import { AgencyOps } from './features/AgencyOps';
import { BorrowerPortal } from './features/BorrowerPortal';
import { CoLending } from './features/CoLending';
import { Comms } from './features/Comms';
import { Compliance } from './features/Compliance';
import { Connectors } from './features/Connectors';
import { EarlyWarning } from './features/EarlyWarning';
import { Insights } from './features/Insights';
import { Legal } from './features/Legal';
import { Settlement } from './features/Settlement';
import { Showcase } from './features/Showcase';
import { Strategy } from './features/Strategy';
import { WhatIf } from './features/WhatIf';

// Lazy-load the chart-heavy pages so recharts is code-split out of the initial bundle.
const Dashboard = lazy(() => import('./features/Dashboard').then((m) => ({ default: m.Dashboard })));
const Flow = lazy(() => import('./features/Flow').then((m) => ({ default: m.Flow })));
const AccountDetail = lazy(() =>
  import('./features/AccountDetail').then((m) => ({ default: m.AccountDetail })),
);

export function App() {
  return (
    <BrowserRouter>
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<Dashboard />} />
            <Route path="flow" element={<Flow />} />
            <Route path="accounts" element={<Accounts />} />
            <Route path="accounts/:accountId" element={<AccountDetail />} />
            <Route path="strategy" element={<Strategy />} />
            <Route path="compliance" element={<Compliance />} />
            <Route path="connectors" element={<Connectors />} />
            <Route path="comms" element={<Comms />} />
            <Route path="insights" element={<Insights />} />
            <Route path="agency" element={<AgencyOps />} />
            <Route path="settlement" element={<Settlement />} />
            <Route path="co-lending" element={<CoLending />} />
            <Route path="early-warning" element={<EarlyWarning />} />
            <Route path="what-if" element={<WhatIf />} />
            <Route path="legal" element={<Legal />} />
            <Route path="portal" element={<BorrowerPortal />} />
            <Route path="showcase" element={<Showcase />} />
          </Route>
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
