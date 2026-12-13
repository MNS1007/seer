import { Navigate, Route, Routes } from "react-router-dom";
import { RunProvider } from "./lib/run";
import TopBar from "./components/TopBar";
import Notices from "./components/Notices";
import CasePage from "./pages/CasePage";
import EvidencePage from "./pages/EvidencePage";
import ReasoningPage from "./pages/ReasoningPage";
import ClipsPage from "./pages/ClipsPage";
import SimPage from "./pages/SimPage";
import ResultsPage from "./pages/ResultsPage";
import { InspectorProvider } from "./components/Inspector";
import s from "./App.module.css";

export default function App() {
  return (
    <RunProvider>
      <InspectorProvider>
        <div className={s.shell}>
          <TopBar />
          <Notices />
          <main className={s.main}>
            <Routes>
              <Route path="/" element={<CasePage />} />
              <Route path="/evidence" element={<EvidencePage />} />
              <Route path="/reasoning" element={<ReasoningPage />} />
              <Route path="/clips" element={<ClipsPage />} />
              <Route path="/sim" element={<SimPage />} />
              <Route path="/results" element={<ResultsPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </main>
        </div>
      </InspectorProvider>
    </RunProvider>
  );
}
