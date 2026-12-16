import { useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";

import { Sidebar, SidebarWidgetsProvider } from "./components/Sidebar";
import Home from "./pages/Home";
import UpcomingMatches from "./pages/UpcomingMatches";
import PlayerStats from "./pages/PlayerStats";
import HeadToHead from "./pages/HeadToHead";
import Tournaments from "./pages/Tournaments";
import Predict from "./pages/Predict";
import RecentMatches from "./pages/RecentMatches";
import Backtesting from "./pages/Backtesting";
import WorldRankings from "./pages/WorldRankings";
import BettingTools from "./pages/BettingTools";
import ModelLab from "./pages/ModelLab";
import DataQuality from "./pages/DataQuality";

export default function App() {
  const [collapsed, setCollapsed] = useState(false);
  return (
    <BrowserRouter>
      <SidebarWidgetsProvider>
        <div className="st-app">
          <Sidebar collapsed={collapsed} onToggle={() => setCollapsed((v) => !v)} />
          <main className={`st-main${collapsed ? " collapsed" : ""}`}>
            <div className="st-main-block">
              <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/upcoming" element={<UpcomingMatches />} />
              <Route path="/player-stats" element={<PlayerStats />} />
              <Route path="/head-to-head" element={<HeadToHead />} />
              <Route path="/tournaments" element={<Tournaments />} />
              <Route path="/predict" element={<Predict />} />
              <Route path="/recent-matches" element={<RecentMatches />} />
              <Route path="/backtesting" element={<Backtesting />} />
              <Route path="/world-rankings" element={<WorldRankings />} />
              <Route path="/betting-tools" element={<BettingTools />} />
              <Route path="/model-lab" element={<ModelLab />} />
              <Route path="/data-quality" element={<DataQuality />} />
              </Routes>
            </div>
          </main>
        </div>
      </SidebarWidgetsProvider>
    </BrowserRouter>
  );
}