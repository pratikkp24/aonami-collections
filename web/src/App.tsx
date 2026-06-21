import { lazy, Suspense } from 'react';
import { BrowserRouter, Route, Routes } from 'react-router-dom';
import { Shell } from './components/Shell';
import { Loading } from './components/primitives';
import { Accounts } from './features/Accounts';
import { Compliance } from './features/Compliance';
import { Connectors } from './features/Connectors';
import { Insights } from './features/Insights';
import { Showcase } from './features/Showcase';
import { Strategy } from './features/Strategy';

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
            <Route path="insights" element={<Insights />} />
            <Route path="showcase" element={<Showcase />} />
          </Route>
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
