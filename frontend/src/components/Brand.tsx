import { Compass } from "lucide-react";
import { Link } from "react-router-dom";

export default function Brand() {
  return (
    <Link
      to="/"
      aria-label="Atlas Search home"
      className="group inline-flex items-center gap-2.5 rounded-lg py-1"
    >
      <span className="grid h-9 w-9 place-items-center rounded-xl bg-linear-to-br from-accent-300 to-accent-500 text-ink-950 shadow-[0_10px_28px_-10px_rgba(242,179,93,0.7)] transition-transform duration-200 group-hover:scale-105">
        <Compass className="h-5 w-5" strokeWidth={2.4} />
      </span>
      <span className="text-[17px] font-semibold tracking-tight text-mist-50">
        Atlas<span className="ml-1 font-light text-mist-300">Search</span>
      </span>
    </Link>
  );
}
