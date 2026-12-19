import { useState } from "react";

/** A small "i" that explains a term on hover, keyboard focus or tap. */
export default function Tip({ label, children, className = "" }) {
  const [open, setOpen] = useState(false);
  return (
    <span className={`relative inline-flex align-middle ${className}`} onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onClick={() => setOpen((o) => !o)}
        className="relative grid h-4 w-4 place-items-center rounded-full border border-line-strong before:absolute before:-inset-1.5 font-serif text-[10px] font-bold italic text-slate-400 hover:text-white"
      >
        i
      </button>
      {open && (
        <span
          role="tooltip"
          className="absolute top-6 left-1/2 z-30 w-60 -translate-x-1/2 rounded-lg border border-line-strong bg-obsidian p-3 text-start text-[11px] leading-relaxed font-normal tracking-normal text-slate-300 normal-case shadow-2xl"
        >
          {children}
        </span>
      )}
    </span>
  );
}
