import React, { Suspense, lazy } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { WorkspaceProvider } from './context/WorkspaceContext';
import { AppShell } from './components/layout/AppShell';
import { OverviewDashboard } from './pages/OverviewDashboard';

const DatasetManagement = lazy(() =>
  import('./pages/DatasetManagement').then((m) => ({ default: m.DatasetManagement }))
);
const ExploratoryDataAnalysis = lazy(() =>
  import('./pages/ExploratoryDataAnalysis').then((m) => ({ default: m.ExploratoryDataAnalysis }))
);
const DataQualityCleaning = lazy(() =>
  import('./pages/DataQualityCleaning').then((m) => ({ default: m.DataQualityCleaning }))
);
const CustomerSatisfactionIntelligence = lazy(() =>
  import('./pages/CustomerSatisfactionIntelligence').then((m) => ({
    default: m.CustomerSatisfactionIntelligence,
  }))
);
const MachineLearningLab = lazy(() =>
  import('./pages/MachineLearningLab').then((m) => ({ default: m.MachineLearningLab }))
);
const PredictionStudio = lazy(() =>
  import('./pages/PredictionStudio').then((m) => ({ default: m.PredictionStudio }))
);
const AiBusinessInsights = lazy(() =>
  import('./pages/AiBusinessInsights').then((m) => ({ default: m.AiBusinessInsights }))
);
const ReportsExports = lazy(() =>
  import('./pages/ReportsExports').then((m) => ({ default: m.ReportsExports }))
);
const SettingsProjectInfo = lazy(() =>
  import('./pages/SettingsProjectInfo').then((m) => ({ default: m.SettingsProjectInfo }))
);

const RouteFallback: React.FC = () => (
  <div className="rounded-xl border border-[#E5EAF3] bg-white p-8 text-center text-sm text-[#64748B]">
    Loading workspace…
  </div>
);

export function App() {
  return (
    <WorkspaceProvider>
      <AppShell>
        <Suspense fallback={<RouteFallback />}>
          <Routes>
            <Route path="/" element={<OverviewDashboard />} />
            <Route path="/datasets" element={<DatasetManagement />} />
            <Route path="/eda" element={<ExploratoryDataAnalysis />} />
            <Route path="/cleaning" element={<DataQualityCleaning />} />
            <Route path="/intelligence" element={<CustomerSatisfactionIntelligence />} />
            <Route path="/ml-lab" element={<MachineLearningLab />} />
            <Route path="/prediction" element={<PredictionStudio />} />
            <Route path="/insights" element={<AiBusinessInsights />} />
            <Route path="/reports" element={<ReportsExports />} />
            <Route path="/settings" element={<SettingsProjectInfo />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </AppShell>
    </WorkspaceProvider>
  );
}

export default App;
