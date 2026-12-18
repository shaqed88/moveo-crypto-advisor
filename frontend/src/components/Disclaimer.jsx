import { t } from "../i18n.jsx";

/** The one disclaimer line used under the Advisor chat and the Portfolio Simulator. */
export default function Disclaimer({ className = "" }) {
  return (
    <p className={`text-center text-xs text-slate-400 ${className}`}>
      {t("Educational tool · Not financial advice · Crypto prices can swing sharply")}
    </p>
  );
}
