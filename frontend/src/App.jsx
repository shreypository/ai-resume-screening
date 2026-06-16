import React from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import ProtectedRoute, { AdminRoute, PublicOnlyRoute } from "./components/ProtectedRoute.jsx";
import Layout from "./components/Layout.jsx";
import Login from "./pages/Login.jsx";
import Register from "./pages/Register.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import JobView from "./pages/JobView.jsx";
import EvaluationPage from "./pages/EvaluationPage.jsx";
import SemanticSearch from "./pages/SemanticSearch.jsx";
import GlobalChat from "./pages/GlobalChat.jsx";
import Shortlists from "./pages/Shortlists.jsx";
import Admin from "./pages/Admin.jsx";

export default function App() {
  return (
    <Routes>
      {/* public */}
      <Route element={<PublicOnlyRoute />}>
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
      </Route>

      {/* protected */}
      <Route element={<ProtectedRoute />}>
        <Route element={<Layout />}>
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/jobs/:id" element={<JobView />} />
          <Route path="/search" element={<SemanticSearch />} />
          <Route path="/chat" element={<GlobalChat />} />
          <Route path="/shortlists" element={<Shortlists />} />
          {/* admin-only */}
          <Route element={<AdminRoute />}>
            <Route path="/admin" element={<Admin />} />
          </Route>
        </Route>
        <Route path="/evaluations/:id" element={<EvaluationPage />} />
      </Route>

      {/* fallback */}
      <Route path="/" element={<Navigate to="/dashboard" replace />} />
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  );
}
