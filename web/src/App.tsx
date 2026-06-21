import { BrowserRouter, Route, Routes } from 'react-router-dom';
import { Shell } from './components/Shell';
import { AccountDetail } from './features/AccountDetail';
import { Accounts } from './features/Accounts';
import { Compliance } from './features/Compliance';
import { Dashboard } from './features/Dashboard';
import { Showcase } from './features/Showcase';
import { Strategy } from './features/Strategy';

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<Dashboard />} />
          <Route path="accounts" element={<Accounts />} />
          <Route path="accounts/:accountId" element={<AccountDetail />} />
          <Route path="strategy" element={<Strategy />} />
          <Route path="compliance" element={<Compliance />} />
          <Route path="showcase" element={<Showcase />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
