import { t } from "../../i18n.jsx";
import { useEffect, useState } from "react";
import { getBacktest, getRisk, getStress } from "../../api";
import BacktestChart from "./BacktestChart";
import { Diversification, MetricCards } from "./RiskMetrics";
import StressTest from "./StressTest";
import WhatIfCard from "./WhatIfCard";

function Toggle({ options, value, onChange }) {
  return (
    <div className="flex rounded-lg border border-line bg-surface-2 p-0.5">
      {options.map(([v, l]) => (
        <button
          key={v}
          onClick={() => onChange(v)}
          aria-pressed={value === v}
          className={`rounded-md px-2.5 py-1 text-[11px] font-semibold transition ${value === v ? "bg-white/10 text-white" : "text-slate-500 hover:text-slate-300"}`}
        >
          {l}
        </button>
      ))}
    </div>
  );
}

function Panel({ title, subtitle, right, children, loading }) {
  return (
    <section className="card p-5">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-white">{title}</h3>
          {subtitle && <p className="mt-0.5 text-[11px] text-slate-500">{subtitle}</p>}
        </div>
        {right}
      </div>
      <div className={`transition-opacity ${loading ? "opacity-50" : ""}`}>{children}</div>
    </section>
  );
}

const RETRY_S = 25;
const MAX_RETRIES = 4;

/**
 * Fetch `fn()` whenever deps change, debounced 300 ms (the amount slider moves fast).
 * Keeps the last result while reloading. If a data provider is rate-limiting (HTTP 503 from
 * our API), it retries by itself every 25 s, up to 4 times, with a visible countdown.
 */
function useQuantResource(fn, deps) {
  const [state, setState] = useState({ data: null, loading: true, error: null, retryIn: null });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => setAttempt(0), deps); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let alive = true;
    let countdown;
    setState((s) => ({ ...s, loading: true, retryIn: null }));
    const id = setTimeout(() => {
      fn()
        .then((data) => alive && setState({ data, loading: false, error: null, retryIn: null }))
        .catch((e) => {
          if (!alive) return;
          const canRetry = e.status === 503 && attempt < MAX_RETRIES;
          setState((s) => ({ ...s, loading: false, error: e.message, retryIn: canRetry ? RETRY_S : null }));
          if (canRetry) {
            countdown = setInterval(() => {
              setState((s) => {
                if (s.retryIn <= 1) {
                  clearInterval(countdown);
                  setAttempt((a) => a + 1);
                  return { ...s, retryIn: null };
                }
                return { ...s, retryIn: s.retryIn - 1 };
              });
            }, 1000);
          }
        });
    }, 300);
    return () => {
      alive = false;
      clearTimeout(id);
      clearInterval(countdown);
    };
  }, [...deps, attempt]); // eslint-disable-line react-hooks/exhaustive-deps
  return state;
}

const Skeleton = ({ h }) => <div className="animate-pulse rounded-xl bg-white/[0.03]" style={{ height: h }} />;

/**
 * Risk metrics, DCA-vs-lump-sum backtest and stress tests for the simulated portfolio.
 * Everything comes from the backend quant engine (the same functions the AI calls).
 */
export default function QuantLab({ amount, risk, onRisk }) {
  const [windowDays, setWindowDays] = useState(180);
  const [frequency, setFrequency] = useState("monthly");
  const risk_ = useQuantResource(() => getRisk(amount, risk, windowDays), [amount, risk, windowDays]);
  const backtest = useQuantResource(() => getBacktest(amount, risk, frequency, windowDays), [amount, risk, frequency, windowDays]);
  const stress = useQuantResource(() => getStress(amount, risk), [amount, risk]);
  const data = { risk: risk_.data, backtest: backtest.data, stress: stress.data };
  const loading = { risk: risk_.loading, backtest: backtest.loading, stress: stress.loading };
  const errors = { risk: risk_.error, backtest: backtest.error, stress: stress.error };
  const retryIn = { risk: risk_.retryIn, backtest: backtest.retryIn, stress: stress.retryIn };

  useEffect(() => {
    if (data.risk) onRisk?.(data.risk);
  }, [data.risk]); // eslint-disable-line react-hooks/exhaustive-deps

  const err = (k) =>
    errors[k] && (
      <p className="mb-3 text-xs text-amber-300">
        {errors[k]}
        {retryIn[k] != null && <span className="text-slate-400"> · {t("retrying automatically in {n}s", { n: retryIn[k] })}</span>}
      </p>
    );

  return (
    <div className="mt-8 space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold text-white">
            {t("Quant Lab")}
            <span className="rounded-full border border-accent/30 bg-accent/10 px-2 py-0.5 text-[10px] font-semibold tracking-wide text-accent uppercase">
              {t("Fixed formulas")}
            </span>
          </h2>
          <p className="text-xs text-slate-500">
            {t("Computed from real daily CoinGecko prices by fixed formulas, never by the AI. Hover a ? to see what a number means.")}
          </p>
        </div>
        <Toggle options={[[90, t("90 days")], [180, t("180 days")]]} value={windowDays} onChange={setWindowDays} />
      </div>

      <Panel
        title={t("Risk & return")}
        subtitle={data.risk ? `${data.risk.start_date} → ${data.risk.end_date} · ${t("bought once and held · digital dollars stay at $1")}` : t("Loading price history…")}
        loading={loading.risk}
      >
        {err("risk")}
        {data.risk ? (
          <div className="space-y-2.5">
            <MetricCards risk={data.risk} />
            <Diversification risk={data.risk} />
          </div>
        ) : (
          !errors.risk && <Skeleton h={190} />
        )}
      </Panel>

      <Panel
        title={t("Monthly vs. all at once · what would have happened")}
        subtitle={t("What would have happened if you had invested this amount at the start of the window")}
        right={<Toggle options={[["biweekly", t("Every 2 weeks")], ["monthly", t("Monthly")]]} value={frequency} onChange={setFrequency} />}
        loading={loading.backtest}
      >
        {err("backtest")}
        {data.backtest ? <BacktestChart backtest={data.backtest} /> : !errors.backtest && <Skeleton h={330} />}
      </Panel>

      <Panel title={t("Stress test")} subtitle={t("One click: how many dollars a big market event would cost today's holdings")} loading={loading.stress}>
        {err("stress")}
        {data.stress ? <StressTest stress={data.stress} /> : !errors.stress && <Skeleton h={160} />}
      </Panel>

      <Panel title={t("What if…? on your saved portfolio")} subtitle={t("Shocks by type of coin on your latest saved portfolio · computed by a fixed formula, not by the AI")}>
        <WhatIfCard />
      </Panel>
    </div>
  );
}
