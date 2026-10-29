import { Routes, Route } from "react-router-dom";
import Sidebar from "./components/Sidebar.jsx";
import Workspaces from "./pages/Workspaces.jsx";
import Collections from "./pages/Collections.jsx";
import ReviewIndex from "./pages/ReviewIndex.jsx";
import Review from "./pages/Review.jsx";
import History from "./pages/History.jsx";
import RunTests from "./pages/RunTests.jsx";
import TestResults from "./pages/TestResults.jsx";
import ConfirmBugs from "./pages/ConfirmBugs.jsx";

export default function App() {
  return (
    <div className="shell">
      <Sidebar />
      <main className="main">
        <div className="container">
          <Routes>
            <Route path="/" element={<Workspaces />} />
            <Route path="/workspaces/:workspaceId" element={<Collections />} />
            <Route path="/review" element={<ReviewIndex />} />
            <Route path="/review/:threadId" element={<Review />} />
            <Route path="/history" element={<History />} />
            <Route path="/run/:collectionUid" element={<RunTests />} />
            <Route path="/test-runs/:runId" element={<TestResults />} />
            <Route path="/test-runs/:runId/bugs" element={<ConfirmBugs />} />
          </Routes>
        </div>
      </main>
    </div>
  );
}
