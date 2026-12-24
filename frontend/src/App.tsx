import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "@/lib/auth";
import Layout from "@/components/Layout";
import { Spinner } from "@/components/ui";
import Login from "@/modules/auth/Login";
import { allRoutes } from "@/modules/registry";
import DevUrlHint from "@/components/DevUrlHint";

function Protected() {
  const { me, loading } = useAuth();
  if (loading) return <Spinner />;
  if (!me) return <Navigate to="/login" replace />;
  return <Layout />;
}

export default function App() {
  return (
    <>
    <DevUrlHint />
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Protected />}>
        {allRoutes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
    </>
  );
}
