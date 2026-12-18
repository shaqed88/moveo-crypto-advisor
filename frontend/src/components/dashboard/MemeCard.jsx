import { useEffect, useLayoutEffect, useRef, useState } from "react";

const CAPTION =
  "pointer-events-none absolute inset-x-3 text-center font-black uppercase leading-tight tracking-wide text-white [overflow-wrap:anywhere] " +
  "[font-family:Impact,'Anton','Arial_Black',sans-serif] [text-shadow:2px_2px_0_#000,-2px_2px_0_#000,2px_-2px_0_#000,-2px_-2px_0_#000]";
// One fixed height for image, loading and text-only states, so the card never jumps
const WELL = "relative grid h-72 w-full place-items-center overflow-hidden rounded-lg border border-line bg-obsidian";

// Templates whose blank space is not at the top and bottom. Keyed by the imgflip file name; the
// box is in % of the image, so the text lands in the blank part and never covers the comic's own text.
const LAYOUTS = {
  // The Scroll of Truth: the text goes on the blank scroll (bottom-left panel)
  "21tqf4.jpg": { ratio: 1280 / 1236, box: { left: "18.6%", top: "57%", width: "17.2%", height: "24.5%" } },
};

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
      ) : LAYOUTS[meme.image?.split("/").pop()] ? (
        <BoxedMeme meme={meme} layout={LAYOUTS[meme.image.split("/").pop()]} dimmed={dimmed} onError={() => setBroken(true)} />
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
          {meme.top && <figcaption dir="auto" className={`${CAPTION} top-2 text-base sm:text-xl`}>{meme.top}</figcaption>}
          {meme.bottom && <figcaption dir="auto" className={`${CAPTION} bottom-2 text-base sm:text-xl`}>{meme.bottom}</figcaption>}
        </figure>
      )}
    </div>
  );
}

/** A template with a fixed text box: the frame keeps the image's shape so the % box sits in the right place. */
function BoxedMeme({ meme, layout, dimmed, onError }) {
  const box = useRef(null);
  // The blank area is small, so the text starts at 14px and shrinks until all of it fits
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const fit = () => {
      let size = 14;
      el.style.fontSize = `${size}px`;
      while (size > 6 && (el.scrollHeight > el.clientHeight || el.scrollWidth > el.clientWidth)) {
        size -= 0.5;
        el.style.fontSize = `${size}px`;
      }
    };
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [meme.top, meme.bottom]);
  // The largest image-shaped frame that fits the card: limited by its width and by its height
  return (
    <div className="absolute inset-0 grid place-items-center" style={{ containerType: "size" }}>
    <figure
      className={`relative transition-opacity ${dimmed ? "opacity-40" : ""}`}
      style={{ aspectRatio: layout.ratio, width: `min(100cqw, ${layout.ratio * 100}cqh)` }}
    >
      <img
        key={meme.image}
        src={meme.image}
        alt={meme.caption || `${meme.template} meme: ${meme.top} / ${meme.bottom}`}
        onError={onError}
        referrerPolicy="no-referrer"
        className="block h-full w-full object-contain"
      />
      <figcaption
        ref={box}
        className="pointer-events-none absolute flex flex-col items-center justify-center gap-[0.4em] overflow-hidden text-center font-bold uppercase leading-tight text-slate-900 [overflow-wrap:anywhere]"
        style={layout.box}
        title={[meme.top, meme.bottom].filter(Boolean).join(" / ")}
      >
        {meme.top && <span dir="auto">{meme.top}</span>}
        {meme.bottom && <span dir="auto" className="text-[0.85em] font-semibold text-slate-700">{meme.bottom}</span>}
      </figcaption>
    </figure>
    </div>
  );
}
