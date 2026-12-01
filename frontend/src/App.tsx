import { Route, Routes } from "react-router";

import { Layout } from "./components/layout/Layout";
import { HomePage } from "./pages/HomePage";
import { LoginPage } from "./pages/LoginPage";
import { RegisterPage } from "./pages/RegisterPage";
import { ComingSoonPage, NotFoundPage } from "./pages/StatusPages";

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<HomePage />} />
        <Route path="login" element={<LoginPage />} />
        <Route path="register" element={<RegisterPage />} />
        <Route path="upload" element={<ComingSoonPage title="Загрузка видео" />} />
        <Route path="studio" element={<ComingSoonPage title="Мои видео" />} />
        <Route path="results" element={<ComingSoonPage title="Поиск" />} />
        <Route path="feed/:section" element={<ComingSoonPage title="Раздел в разработке" />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
