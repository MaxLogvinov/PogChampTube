import { Route, Routes } from "react-router";

import { Layout } from "./components/layout/Layout";
import { ChannelPage } from "./pages/ChannelPage";
import { HistoryPage } from "./pages/HistoryPage";
import { HomePage } from "./pages/HomePage";
import { LoginPage } from "./pages/LoginPage";
import { ModerationPage } from "./pages/ModerationPage";
import { PlaylistPage } from "./pages/PlaylistPage";
import { RegisterPage } from "./pages/RegisterPage";
import { SearchPage } from "./pages/SearchPage";
import { ShortsRoute } from "./pages/ShortsPage";
import { UploadPage } from "./pages/UploadPage";
import { WatchPage } from "./pages/WatchPage";
import { ComingSoonPage, EmptySectionPage, NotFoundPage } from "./pages/StatusPages";
import { StudioPage } from "./pages/StudioPage";

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<HomePage />} />
        <Route path="login" element={<LoginPage />} />
        <Route path="register" element={<RegisterPage />} />
        <Route path="upload" element={<UploadPage />} />
        <Route path="watch" element={<WatchPage />} />
        <Route path="studio" element={<StudioPage />} />
        <Route path="results" element={<SearchPage />} />
        <Route path="playlist" element={<PlaylistPage />} />
        <Route path="moderation" element={<ModerationPage />} />
        <Route path="shorts/:id?" element={<ShortsRoute />} />
        <Route path="feed/history" element={<HistoryPage />} />
        <Route path="feed/subscriptions" element={<ComingSoonPage title="Подписки" />} />
        <Route path="feed/:section" element={<EmptySectionPage />} />
        {/* /@handle — the page itself checks the "@" prefix and the handle format */}
        <Route path=":handle" element={<ChannelPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
