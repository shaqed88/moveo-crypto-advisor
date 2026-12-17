import { useEffect, useState } from "react";

const CAPTION =
  "pointer-events-none absolute inset-x-3 text-center font-black uppercase leading-tight tracking-wide text-white [overflow-wrap:anywhere] " +
  "[font-family:Impact,'Anton','Arial_Black',sans-serif] [text-shadow:2px_2px_0_#000,-2px_2px_0_#000,2px_-2px_0_#000,-2px_-2px_0_#000]";

/** A template image with our own caption drawn on top. If the image can't load, a text-only meme. */
export default function MemeCard({ meme }) {
  const [broken, setBroken] = useState(false);
  useEffect(() => setBroken(false), [meme?.id]);
  if (!meme) return null;

  if (broken) {
    return (
      <div className="grid min-h-56 place-items-center rounded-xl border border-line bg-[#05070c] p-6 text-center font-mono">
        <div>
          <p className="text-lg font-bold uppercase text-white">{meme.top || meme.caption || meme.template}</p>
          <p className="mt-3 text-4xl">😅</p>
          <p className="mt-3 text-lg font-bold uppercase text-white">{meme.bottom}</p>
        </div>
      </div>
    );
  }
  return (
    <figure className="relative mx-auto w-full max-w-sm overflow-hidden rounded-xl bg-black">
      <img
        key={meme.id}
        src={meme.image}
        alt={meme.caption || `${meme.template} meme: ${meme.top} / ${meme.bottom}`}
        onError={() => setBroken(true)}
        referrerPolicy="no-referrer"
        className="block max-h-72 w-full object-contain"
      />
      {meme.top && <figcaption className={`${CAPTION} top-2 text-base sm:text-xl`}>{meme.top}</figcaption>}
      {meme.bottom && <figcaption className={`${CAPTION} bottom-2 text-base sm:text-xl`}>{meme.bottom}</figcaption>}
    </figure>
  );
}
