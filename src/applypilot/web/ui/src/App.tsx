import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Shell } from "./components/Shell";
import { ToastProvider } from "./components/Toast";
import { Dashboard } from "./components/Dashboard";
import { JobsPage } from "./pages/JobsPage";
import { SetupPage } from "./pages/SetupPage";
import { JobSpyPage } from "./pages/JobSpyPage";

export default function App() {
  return (
    <ToastProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<Dashboard />} />
            <Route path="jobs" element={<JobsPage />} />
            <Route path="setup" element={<SetupPage />} />
            <Route path="jobspy" element={<JobSpyPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </ToastProvider>
  );
}
