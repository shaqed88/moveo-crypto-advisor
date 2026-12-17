import { useEffect, useState } from "react";

const CAPTION =
  "pointer-events-none absolute inset-x-3 text-center font-black uppercase leading-tight tracking-wide text-white [overflow-wrap:anywhere] " +
  "[font-family:Impact,'Anton','Arial_Black',sans-serif] [text-shadow:2px_2px_0_#000,-2px_2px_0_#000,2px_-2px_0_#000,-2px_-2px_0_#000]";
// One fixed height for image, loading and text-only states, so the card never jumps
const WELL = "relative grid h-72 w-full place-items-center overflow-hidden rounded-lg border border-line bg-obsidian";

/** A template image with our own caption drawn on top. If the image can't load, a text-only meme. */
export default function MemeCard({ meme, dimmed = false }) {
  const [broken, setBroken] = useState(false);
  useEffect(() => setBroken(false), [meme?.image]);
  if (!meme) return <div className={WELL} aria-busy="true" />;

  return (
    <div className={WELL}>
      {broken ? (
        <div className={`max-w-sm p-6 text-center font-mono text-lg font-bold uppercase text-white transition-opacity ${dimmed ? "opacity-40" : ""}`}>
          <p>{meme.top || meme.caption || meme.template}</p>
          <p className="mx-auto my-5 h-px w-16 bg-line-strong" />
          <p>{meme.bottom}</p>
        </div>
      ) : (
        <figure className={`relative h-full w-full max-w-sm transition-opacity ${dimmed ? "opacity-40" : ""}`}>
          <img
            key={meme.image}
            src={meme.image}
            alt={meme.caption || `${meme.template} meme: ${meme.top} / ${meme.bottom}`}
            onError={() => setBroken(true)}
            referrerPolicy="no-referrer"
            className="block h-full w-full object-contain"
          />
          {meme.top && <figcaption className={`${CAPTION} top-2 text-base sm:text-xl`}>{meme.top}</figcaption>}
          {meme.bottom && <figcaption className={`${CAPTION} bottom-2 text-base sm:text-xl`}>{meme.bottom}</figcaption>}
        </figure>
      )}
    </div>
  );
}
