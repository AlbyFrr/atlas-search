import { Link } from "react-router-dom";

export default function Footer() {
  return (
    <footer className="mt-16 border-t border-white/5">
      <div className="mx-auto flex w-full max-w-6xl flex-col items-start justify-between gap-3 px-4 py-6 text-xs text-mist-500 sm:flex-row sm:items-center sm:px-6">
        <p>Atlas Search — a small, independent index of permitted public pages.</p>
        <nav aria-label="Footer" className="flex items-center gap-4">
          <Link to="/analytics" className="transition-colors hover:text-mist-200">
            Analytics
          </Link>
          <Link to="/admin" className="transition-colors hover:text-mist-200">
            Admin
          </Link>
          <a
            href="/docs"
            target="_blank"
            rel="noreferrer"
            className="transition-colors hover:text-mist-200"
          >
            API docs
          </a>
        </nav>
      </div>
    </footer>
  );
}
