import { createContext, useContext, useEffect, useState } from "react";
import { flushSync } from "react-dom";
import HE from "./i18n.he.js";

/*
 * A small English/Hebrew dictionary, no library.
 * The English text is the key: t("Refresh") returns "רענון" in Hebrew and "Refresh" in English,
 * so a missing translation simply shows the English. {name} placeholders are filled from vars.
 *
 * Why a module-level `t` works: LangRoot renders <App /> itself, so a language change
 * re-renders the whole tree (no component is memoized), and every t() call reads the new language.
 */
const KEY = "cryptoadvisor.lang";
let current = localStorage.getItem(KEY) === "he" ? "he" : "en";

export function t(text, vars) {
  let out = current === "he" ? (HE[text] ?? text) : text;
  if (vars) out = out.replace(/\{(\w+)\}/g, (m, k) => (vars[k] ?? m));
  return out;
}
export const lang = () => current;
export const locale = () => (current === "he" ? "he-IL" : "en-US");

/** Numbers, prices and percentages stay left-to-right inside Hebrew text ("+3.4%", not "%3.4+"). */
export const ltr = (s) => `\u2066${s}\u2069`;

const Ctx = createContext({ lang: current, setLang: () => {} });
export const useLang = () => useContext(Ctx);

function apply(l) {
  document.documentElement.lang = l;
  document.documentElement.dir = l === "he" ? "rtl" : "ltr";
}
apply(current);

export function LangRoot({ App }) {
  const [l, setL] = useState(current);
  current = l; // before the children render
  useEffect(() => {
    apply(l);
    localStorage.setItem(KEY, l);
  }, [l]);
  // A short cross-fade instead of a hard jump: the browser snapshots the old page, we switch
  // text and direction in one go, then it fades to the new one. Skipped where unsupported
  // or when the user asked for less motion.
  const setLang = (next) => {
    if (next === l) return;
    const swap = () => {
      apply(next);
      flushSync(() => setL(next));
    };
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (document.startViewTransition && !calm) document.startViewTransition(swap);
    else swap();
  };
  return (
    <Ctx.Provider value={{ lang: l, setLang }}>
      <App />
    </Ctx.Provider>
  );
}
