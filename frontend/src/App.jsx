import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import EvidenceExplorerPage from "./pages/EvidenceExplorerPage";
import IncidentDetailPage from "./pages/IncidentDetailPage";
import IncidentsListPage from "./pages/IncidentsListPage";
import IntegrationsPage from "./pages/IntegrationsPage";
import Landing from "./pages/Landing";
import NewIncidentPage from "./pages/NewIncidentPage";
import OverviewDashboardPage from "./pages/OverviewDashboardPage";
import ReportsPage from "./pages/ReportsPage";
import SettingsPage from "./pages/SettingsPage";
import WorkflowPage from "./pages/WorkflowPage";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route element={<Layout />}>
          <Route path="/overview" element={<OverviewDashboardPage />} />
          <Route path="/incidents" element={<IncidentsListPage />} />
          <Route path="/incidents/new" element={<NewIncidentPage />} />
          <Route path="/incidents/:id" element={<IncidentDetailPage />} />
          <Route path="/evidence" element={<EvidenceExplorerPage />} />
          <Route path="/workflow" element={<WorkflowPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/integrations" element={<IntegrationsPage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
