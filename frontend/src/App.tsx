import { Compass } from "lucide-react";
import { Link, Route, Routes } from "react-router-dom";
import Footer from "./components/Footer";
import Header from "./components/Header";
import AdminPage from "./pages/AdminPage";
import AnalyticsPage from "./pages/AnalyticsPage";
import SearchPage from "./pages/SearchPage";

function NotFound() {
  return (
    <div className="mx-auto flex w-full max-w-xl flex-col items-center px-4 pt-20 text-center">
      <span className="grid h-14 w-14 place-items-center rounded-2xl border border-white/10 bg-white/5">
        <Compass className="h-6 w-6 text-accent-300" aria-hidden="true" />
      </span>
      <h1 className="mt-5 text-2xl font-semibold tracking-tight text-mist-50">Page not found</h1>
      <p className="mt-2 text-sm text-mist-400">
        This route is not part of Atlas Search. Head back to the search page to look through the
        index.
      </p>
      <Link to="/" className="btn-primary mt-6">
        Back to search
      </Link>
    </div>
  );
}

export default function App() {
  return (
    <div className="flex min-h-screen flex-col">
      <Header />
      <main className="flex-1">
        <Routes>
          <Route path="/" element={<SearchPage />} />
          <Route path="/analytics" element={<AnalyticsPage />} />
          <Route path="/admin" element={<AdminPage />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
      <Footer />
    </div>
  );
}
