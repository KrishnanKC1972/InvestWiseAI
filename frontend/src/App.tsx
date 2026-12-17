import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Layout from "./components/Layout";
import { Loading } from "./components/ui";

const AdminDashboardPage = lazy(() => import("./pages/AdminDashboardPage"));
const ArchitecturePage = lazy(() => import("./pages/ArchitecturePage"));
const AssetsPage = lazy(() => import("./pages/AssetsPage"));
const BrokerImportPage = lazy(() => import("./pages/BrokerImportPage"));
const ChatPage = lazy(() => import("./pages/ChatPage"));
const ConsolidatedPortfolioPage = lazy(() => import("./pages/ConsolidatedPortfolioPage"));
const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const LoansPage = lazy(() => import("./pages/LoansPage"));
const LoginPage = lazy(() => import("./pages/LoginPage"));
const LongTermPage = lazy(() => import("./pages/LongTermPage"));
const MutualFundsPage = lazy(() => import("./pages/MutualFundsPage"));
const NotFoundPage = lazy(() => import("./pages/NotFoundPage"));
const ProfilePage = lazy(() => import("./pages/ProfilePage"));
const PropertiesPage = lazy(() => import("./pages/PropertiesPage"));
const RetirementPage = lazy(() => import("./pages/RetirementPage"));
const SchemesPage = lazy(() => import("./pages/SchemesPage"));
const StockDetailPage = lazy(() => import("./pages/StockDetailPage"));
const WealthPage = lazy(() => import("./pages/WealthPage"));

function RequireAuth() {
  const { token, checking } = useAuth();
  if (checking) return <div className="screen-loader"><Loading label="Checking your session…" /></div>;
  if (!token) return <Navigate to="/login" replace />;
  return <Layout />;
}

export default function App() {
  const { token } = useAuth();
  return (
    <Suspense fallback={<div className="screen-loader"><Loading /></div>}>
      <Routes>
        <Route path="/login" element={token ? <Navigate to="/dashboard" replace /> : <LoginPage />} />
        <Route path="/reset-password" element={<LoginPage />} />
        <Route element={<RequireAuth />}>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/broker-import" element={<BrokerImportPage />} />
          <Route path="/broker-portfolio" element={<ConsolidatedPortfolioPage />} />
          <Route path="/wealth" element={<WealthPage />} />
          <Route path="/mutual-funds" element={<MutualFundsPage />} />
          <Route path="/properties" element={<PropertiesPage />} />
          <Route path="/assets" element={<AssetsPage />} />
          <Route path="/loans" element={<LoansPage />} />
          <Route path="/retirement" element={<RetirementPage />} />
          <Route path="/long-term" element={<LongTermPage />} />
          <Route path="/stock/:symbol" element={<StockDetailPage />} />
          <Route path="/chat" element={<ChatPage />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/schemes" element={<SchemesPage />} />
          <Route path="/architecture" element={<ArchitecturePage />} />
          <Route path="/admin" element={<AdminDashboardPage />} />
        </Route>
        <Route path="/" element={<Navigate to={token ? "/dashboard" : "/login"} replace />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Suspense>
  );
}
