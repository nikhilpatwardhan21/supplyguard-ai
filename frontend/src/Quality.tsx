import { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { Activity, ChevronRight, Play, Settings2, X } from "lucide-react";
import { api, type Profile } from "./api";
import "./quality.css";
type Dataset = {
  id: string;
  source_id: string;
  source: string;
  domain: string;
  origin: string;
  name: string;
  version: number;
  metadata: { mapping: Record<string, string> };
};
type Config = {
  weights: Record<string, number>;
  categories: string[];
  severity: Record<string, string>;
  max_age_days: number;
  price_factor: number;
  min_group: number;
  product_catalog: string | null;
  supplier_catalog: string | null;
};
type Dimension = {
  score: number | null;
  checks: number;
  failures: number;
  weight: number;
};
type Metrics = {
  score: number | null;
  dimensions: Record<string, Dimension>;
  issue_count: number;
  affected: number;
  total: number;
  population: string | null;
  weight_sum: number;
  anomalies: Record<string, number>;
  insufficient: Record<string, number>;
  settings: Config;
  severity: Record<string, number>;
  mapping: Record<string, string>;
  reference_versions: Record<string, string>;
};
type Run = {
  run_id: string;
  version: number;
  created_at: string;
  metrics: Metrics;
};
type Health = {
  history: Run[];
  defaults: Config;
  rules: Record<string, string>;
  levels: string[];
};
type Column = {
  column: string;
  field: string | null;
  type: string;
  missing: number;
  missing_pct: number;
  total: number;
  unique: number;
  duplicates: number;
  invalid: number;
  top: [string, number][];
  stats?: Record<string, number>;
};
type Issue = {
  id: string;
  rule: string;
  created_at: string;
  severity: string;
  state: string;
  source: string;
  dataset: string;
  version: number;
  evidence: {
    line: number;
    field: string;
    expected: string;
    observed: string;
    method?: string;
    dimension: string;
    group?: string;
    action?: string;
    peers?: number;
    previous?: number;
    first_line?: number;
    isolation_score?: number | null;
  };
};
const fmt = (n: number) =>
  n.toLocaleString("en-US", { maximumFractionDigits: 2 });
const pct = (v: number | null) => (v == null ? "N/A" : fmt(v) + "%");
const date = (s: string) => new Date(s).toLocaleString();
function ColumnList({ dataset, run }: { dataset: string; run: string }) {
  const q = useQuery({
    queryKey: ["profile", dataset, run],
    queryFn: () =>
      api<Column[]>("datasets/" + dataset + "/profile?run_id=" + run),
  });
  if (!q.data) return <p>{q.error?.message || "Loading profiles…"}</p>;
  return (
    <section className="qblock">
      <h3>Column profiles</h3>
      <p>Expand a column to see its distribution and frequent values.</p>
      {q.data.map((c) => (
        <details className="profile" key={c.column}>
          <summary>
            <strong>{c.column}</strong>
            <span>{c.type}</span>
            <div>
              <meter
                value={c.missing_pct}
                max="100"
                aria-label={c.column + " missing percentage"}
              />
              {pct(c.missing_pct)} missing
            </div>
          </summary>
          <dl>
            {Object.entries({
              Rows: c.total,
              Missing: c.missing,
              Distinct: c.unique,
              Repeats: c.duplicates,
              "Invalid formats": c.invalid,
              ...c.stats,
            }).map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{fmt(v)}</dd>
              </div>
            ))}
          </dl>
          {c.field === "price" && c.stats && (
            <div>
              <h4>Price distribution</h4>
              <p>
                All values in this column. Check currencies and units before
                comparing. See issue evidence for comparable peers.
              </p>
              {["min", "p25", "median", "p75", "max"].map((k) => (
                <div className="opBar" key={k}>
                  <span>{k}</span>
                  <progress
                    aria-label={k}
                    max={Math.max(1, c.stats!.max - c.stats!.min)}
                    value={c.stats![k] - c.stats!.min}
                  />
                  <b>{fmt(c.stats![k])}</b>
                </div>
              ))}
            </div>
          )}
          <p>Mapped field · {c.field || "Unmapped"}</p>
          <h4>Most frequent</h4>
          {c.top.length
            ? c.top.map(([v, n], i) => (
                <div className="freq" key={i}>
                  <span>{v}</span>
                  <b>{fmt(n)}</b>
                </div>
              ))
            : "No values"}
        </details>
      ))}
    </section>
  );
}
import { Launch } from "./Approvals";
function Evidence({ id, close }: { id: string; close: () => void }) {
  const { data: d, error } = useQuery({
    queryKey: ["evidence", id],
    queryFn: () =>
      api<Issue & { headers: string[]; original: string[] }>(
        "quality/issues/" + id,
      ),
  });
  const e = d?.evidence;
  return (
    <section className="qblock evidence">
      <div className="heading">
        <h3>Record evidence</h3>
        <button aria-label="Close evidence" onClick={close}>
          <X />
        </button>
      </div>
      {d && e ? (
        <>
          <p>
            {d.dataset} · v{d.version} · Record {e.line} · {date(d.created_at)}
          </p>
          <h4>
            {d.rule} · {e.field}
          </h4>
          <p>Observed · {e.observed || "Missing"}</p>
          <p>Expected · {e.expected}</p>
          {e.first_line && <p>First seen in record {e.first_line}</p>}
          {e.method && (
            <>
              <h4>{e.method}</h4>
              {e.group && (
                <p>
                  Comparison group · {e.group}
                  {e.peers ? " · " + e.peers + " observations" : ""}
                </p>
              )}
              {e.previous != null && <p>Previous price · {e.previous}</p>}
              {e.isolation_score != null && (
                <p>
                  Isolation Forest decision score · {e.isolation_score}{" "}
                  (negative suggests unusual)
                </p>
              )}
              <p>
                {e.action ||
                  "Check the original value and confirm the business rule before editing the source."}
              </p>
            </>
          )}
          <Launch kind="issue" id={id} />
          <h4>Original values</h4>
          {Array.from(
            { length: Math.max(d.headers.length, d.original.length) },
            (_, i) => (
              <div className="freq" key={i}>
                <b>{d.headers[i] || "Extra cell"}</b>
                <span>{d.original[i] || "—"}</span>
              </div>
            ),
          )}
        </>
      ) : (
        <p>{error?.message || "Loading record…"}</p>
      )}
    </section>
  );
}
function Issues({
  run,
  health,
  anomalies,
  initial,
}: {
  run: Run;
  health: Health;
  anomalies: boolean;
  initial: string;
}) {
  const [filters, set] = useState<Record<string, string>>({
    dimension: initial,
  });
  const [offset, jump] = useState(0),
    [selected, select] = useState("");
  const params = new URLSearchParams({
    run_id: run.run_id,
    offset: String(offset),
    anomalies: String(anomalies),
    ...filters,
  });
  const { data, error } = useQuery({
    queryKey: ["issues", params.toString()],
    queryFn: () =>
      api<{ total: number; items: Issue[] }>("quality/issues?" + params),
  });
  function control(key: string, label: string, options: string[]) {
    return (
      <select
        key={key}
        aria-label={label}
        value={filters[key] || ""}
        onChange={(e) => {
          set(
            Object.fromEntries(
              Object.entries({ ...filters, [key]: e.target.value }).filter(
                ([, v]) => v,
              ),
            ),
          );
          jump(0);
          select("");
        }}
      >
        <option value="">{label}</option>
        {options.map((v) => (
          <option key={v}>{v}</option>
        ))}
      </select>
    );
  }
  return (
    <>
      <section className="qblock">
        <h3>
          {anomalies ? "Anomaly signals" : "Rule violations"} ·{" "}
          {data ? fmt(data.total) : "…"}
        </h3>
        {anomalies && (
          <>
            <p>
              Review signals before changing data. An outlier alone does not
              prove an error.
            </p>
            <div className="chips">
              {Object.entries(run.metrics.anomalies).map(([k, v]) => (
                <span key={k}>
                  {k} · {fmt(v)}
                </span>
              ))}
            </div>
            {Object.entries(run.metrics.insufficient).map(([k, n]) => (
              <p key={k}>
                Insufficient evidence · {k} ({fmt(n)} values)
              </p>
            ))}
          </>
        )}
        <div className="controls">
          {control("severity", "All severities", health.levels)}
          {control("rule", "All rules", Object.keys(health.rules).sort())}
          {!anomalies &&
            control("dimension", "All dimensions", [
              ...Object.keys(run.metrics.dimensions),
              "Anomalies",
            ])}
          {control("state", "All statuses", ["Open", "Resolved"])}
          {control("sort", "Severity first", ["record", "latest"])}
        </div>
        {error ? (
          <p role="alert">{error.message}</p>
        ) : !data ? (
          <p>Loading issues…</p>
        ) : !data.items.length ? (
          <p>No matching issues.</p>
        ) : (
          <>
            {data.items.map((i) => (
              <div key={i.id}>
                <button
                  className="issue"
                  aria-expanded={selected === i.id}
                  onClick={() => select(selected === i.id ? "" : i.id)}
                >
                  <span className={"pill " + i.severity}>{i.severity}</span>
                  <div>
                    <strong>{i.rule}</strong>
                    <p>
                      {i.evidence.field} · Record {i.evidence.line} · {i.state}
                    </p>
                  </div>
                  <span>{i.evidence.observed.slice(0, 55) || "Missing"}</span>
                  <ChevronRight size={17} />
                </button>
                {selected === i.id && (
                  <Evidence id={selected} close={() => select("")} />
                )}
              </div>
            ))}
            <div className="heading mt-4">
              <button disabled={!offset} onClick={() => jump(offset - 25)}>
                Previous
              </button>
              <span>
                {offset + 1}–{offset + data.items.length} of {fmt(data.total)}
              </span>
              <button
                disabled={offset + 25 >= data.total}
                onClick={() => jump(offset + 25)}
              >
                Next
              </button>
            </div>
          </>
        )}
      </section>
    </>
  );
}
function Options({
  settings,
  health,
  dataset,
  all,
  save,
  busy,
}: {
  settings: Config;
  health: Health;
  dataset: Dataset;
  all: Dataset[];
  save: (cfg: Config) => void;
  busy: boolean;
}) {
  const [c, set] = useState(settings),
    [cats, categories] = useState(settings.categories.join(", "));
  return (
    <form
      className="qblock"
      onSubmit={(e) => {
        e.preventDefault();
        save({
          ...c,
          categories: cats
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean),
        });
      }}
    >
      <h3>Analysis settings</h3>
      <p>
        Changes apply to the next run and become this dataset’s defaults.
        Existing results stay unchanged.
      </p>
      <h4>Relative weights</h4>
      <div className="qfields">
        {Object.entries(c.weights).map(([k, v]) => (
          <label key={k}>
            {k}
            <input
              type="number"
              min={0}
              max={100}
              required
              value={v}
              onChange={(e) =>
                set({
                  ...c,
                  weights: { ...c.weights, [k]: Number(e.target.value) },
                })
              }
            />
          </label>
        ))}
      </div>
      <div className="qfields">
        {(["max_age_days", "price_factor", "min_group"] as const).map(
          (k, i) => (
            <label key={k}>
              {
                [
                  "Maximum age (days)",
                  "Price change factor",
                  "Minimum peer group",
                ][i]
              }
              <input
                type="number"
                required
                min={[1, 1.1, 8][i]}
                max={[36500, 100, 1000][i]}
                step={i === 1 ? 0.1 : 1}
                value={c[k]}
                onChange={(e) => set({ ...c, [k]: Number(e.target.value) })}
              />
            </label>
          ),
        )}
      </div>
      <label>
        Allowed categories (comma-separated)
        <input
          placeholder="Leave blank to allow any category"
          value={cats}
          onChange={(e) => categories(e.target.value)}
        />
      </label>
      <div className="qfields">
        {(["product_catalog", "supplier_catalog"] as const).map((k, i) => (
          <label key={k}>
            {i ? "Supplier" : "Product"} reference
            <select
              value={c[k] || ""}
              onChange={(e) => set({ ...c, [k]: e.target.value || null })}
            >
              <option value="">Skip lookup</option>
              {all
                .filter(
                  (d) =>
                    d.domain === (i ? "Suppliers" : "Products") &&
                    d.origin === dataset.origin &&
                    d.id !== dataset.id &&
                    d.metadata.mapping[i ? "supplier_id" : "sku"],
                )
                .map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.source} · {d.name}
                  </option>
                ))}
            </select>
          </label>
        ))}
      </div>
      <details>
        <summary>Rule severity</summary>
        <div className="qfields">
          {Object.entries(health.rules).map(([k, v]) => (
            <label key={k}>
              {k}
              <select
                value={c.severity[k] || v}
                onChange={(e) =>
                  set({
                    ...c,
                    severity: { ...c.severity, [k]: e.target.value },
                  })
                }
              >
                {health.levels.map((l) => (
                  <option key={l}>{l}</option>
                ))}
              </select>
            </label>
          ))}
        </div>
      </details>
      <button
        className="primary mt-5"
        disabled={busy || !Object.values(c.weights).some(Boolean)}
      >
        Apply and run
      </button>
    </form>
  );
}
function Overview({
  run,
  history,
  drill,
  choose,
}: {
  run: Run;
  history: Run[];
  drill: (name: string) => void;
  choose: (id: string) => void;
}) {
  const m = run.metrics;
  const prior = history[history.findIndex((v) => v.run_id === run.run_id) + 1];
  const comparable =
    prior &&
    m.population &&
    m.population === prior.metrics.population &&
    ["settings", "mapping", "reference_versions"].every(
      (k) =>
        JSON.stringify(prior.metrics[k as keyof Metrics]) ===
        JSON.stringify(m[k as keyof Metrics]),
    ) &&
    Object.keys(m.dimensions).every(
      (k) => prior.metrics.dimensions[k].checks === m.dimensions[k].checks,
    );
  return (
    <>
      <div className="qsummary">
        <section className="qblock qscore">
          <h3>Health score</h3>
          <div
            className="ring"
            style={{
              background:
                "conic-gradient(#087c70 " + (m.score ?? 0) + "%, #e5eeef 0)",
            }}
          >
            <div>
              {m.score == null ? "N/A" : fmt(m.score)}
              <span>out of 100</span>
            </div>
          </div>
          <p>
            {m.score == null
              ? "Insufficient data"
              : prior && comparable && prior.metrics.score != null
                ? fmt(m.score - prior.metrics.score) + " points vs previous run"
                : prior
                  ? "Records or checks may differ"
                  : "First saved run"}
          </p>
        </section>
        <section className="qblock">
          <h3>Quality dimensions</h3>
          {Object.entries(m.dimensions).map(([k, d]) => (
            <button
              className="dimension"
              disabled={!d.checks}
              key={k}
              onClick={() => drill(k)}
            >
              <b>{k}</b>
              <meter min={0} max={100} value={d.score ?? 0} />
              <strong>{pct(d.score)}</strong>
              <span>
                {d.checks
                  ? fmt(d.failures) +
                    " failed / " +
                    fmt(d.checks) +
                    " checks · weight " +
                    d.weight
                  : "No applicable checks"}
              </span>
            </button>
          ))}
          <details>
            <summary>How the score works</summary>
            <p>
              For each dimension, divide passed checks by applicable checks.
              Multiply that percentage by its weight. Sum the contributions and
              divide by the available weight ({m.weight_sum}). Statistical
              signals have no extra penalty.
            </p>
          </details>
        </section>
      </div>
      <div className="totals">
        {Object.entries({
          "Rows checked": m.total,
          "Rows affected": m.affected,
          "Open issues": m.issue_count,
          "Anomaly signals": Object.values(m.anomalies).reduce(
            (a, b) => a + b,
            0,
          ),
        }).map(([k, v]) => (
          <div key={k}>
            {k}
            <strong>{fmt(v)}</strong>
          </div>
        ))}
      </div>
      <div className="chips">
        {Object.entries(m.severity).map(([k, v]) => (
          <span key={k} className={k}>
            {k} · {fmt(v)}
          </span>
        ))}
      </div>
      <section className="qblock">
        <h3>Saved runs</h3>
        <p>
          Choose a run to inspect its original results. Scores can reflect
          different populations.
        </p>
        {history.map((r) => (
          <button
            key={r.run_id}
            className="runrow"
            aria-pressed={r.run_id === run.run_id}
            onClick={() => choose(r.run_id)}
          >
            <strong>v{r.version}</strong>
            <span>
              {date(r.created_at)} · {fmt(r.metrics.total)} rows
            </span>
            <meter value={r.metrics.score ?? 0} max={100} />
            <b>{pct(r.metrics.score)}</b>
          </button>
        ))}
      </section>
    </>
  );
}

export function Quality({ user }: { user: Profile }) {
  const [params, setParams] = useSearchParams();
  const [source, setSource] = useState("");
  const [domain, setDomain] = useState("");
  const list = useQuery({
    queryKey: ["datasets", user.org_id],
    queryFn: async () => {
      const all: Dataset[] = [];
      for (;;) {
        const batch = await api<Dataset[]>("datasets?offset=" + all.length);
        all.push(...batch);
        if (batch.length < 100) return all;
      }
    },
  });
  if (!list.data) return <p>{list.error?.message || "Loading datasets…"}</p>;
  const all = list.data;
  const visible = all.filter(
    (d) =>
      (!source || source === d.source_id) && (!domain || domain === d.domain),
  );
  const d = visible.find((v) => v.id === params.get("dataset")) || visible[0];
  if (!d)
    return (
      <section className="card empty">
        <Activity />
        <h1>Data quality</h1>
        <p>Import a dataset to start reviewing quality.</p>
        <Link to="/datasets">Open datasets</Link>
      </section>
    );
  const version = Number(params.get("version")) || d.version;
  function choose(version: number, id = "") {
    setParams({ dataset: d.id, version: String(version), run: id });
  }
  return (
    <div className="quality">
      <h1>Data quality</h1>
      <p>Review uploaded records, including rejected rows.</p>
      <div className="qfields">
        <label>
          Domain
          <select
            value={domain}
            onChange={(e) => {
              setDomain(e.target.value);
              setSource("");
              setParams({});
            }}
          >
            <option value="">All domains</option>
            {Array.from(new Set(all.map((x) => x.domain))).map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        </label>
        <label>
          Source
          <select
            value={source}
            onChange={(e) => {
              setSource(e.target.value);
              setParams({});
            }}
          >
            <option value="">All sources</option>
            {Array.from(
              new Map(
                all
                  .filter((x) => !domain || x.domain === domain)
                  .map((x) => [x.source_id, x.source]),
              ),
            ).map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Dataset
          <select
            value={d.id}
            onChange={(e) => setParams({ dataset: e.target.value })}
          >
            {visible.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name} · {x.source}
              </option>
            ))}
          </select>
        </label>
        <label>
          Version
          <select
            value={version}
            onChange={(e) => choose(Number(e.target.value))}
          >
            {Array.from({ length: d.version }, (_, i) => (
              <option key={i} value={d.version - i}>
                v{d.version - i}
              </option>
            ))}
          </select>
        </label>
      </div>
      <Report
        key={d.id + version}
        dataset={d}
        all={all}
        user={user}
        version={version}
        id={params.get("run")}
        choose={choose}
      />
    </div>
  );
}
function Report({
  dataset,
  all,
  user,
  version,
  id,
  choose,
}: {
  dataset: Dataset;
  all: Dataset[];
  user: Profile;
  version: number;
  id: string | null;
  choose: (version: number, id: string) => void;
}) {
  const [options, toggle] = useState(false);
  const [tab, show] = useState("Overview"),
    [dim, filter] = useState("");
  const {
    data: h,
    error,
    refetch,
  } = useQuery({
    queryKey: ["quality", dataset.id],
    queryFn: () => api<Health>("datasets/" + dataset.id + "/health"),
  });
  const action = useMutation({
    mutationFn: (cfg: Config | null) =>
      api<Run>(
        "datasets/" + dataset.id + "/analyse?version=" + version,
        cfg,
        user.csrf,
      ),
    // A later tab selection must survive a slow check or history refresh.
    onMutate: () => {
      filter("");
      show("Overview");
    },
    onSuccess: async (result) => {
      await refetch();
      toggle(false);
      choose(version, result.run_id);
    },
  });
  if (!h) return <p>{error?.message || "Loading results…"}</p>;
  const run = h.history.find(
    (r) => r.version === version && (!id || r.run_id === id),
  );
  return (
    <>
      <div className="heading">
        <b>
          {dataset.domain} · {dataset.origin}
        </b>
        <div className="qbuttons">
          {user.role === "admin" && (
            <button onClick={() => toggle(!options)}>
              <Settings2 size={16} /> Settings
            </button>
          )}
          {user.role !== "analyst" && (
            <button
              disabled={action.isPending}
              className="primary"
              onClick={() => action.mutate(null)}
            >
              <Play size={16} />
              {action.isPending ? "Analysing…" : "Run checks"}
            </button>
          )}
        </div>
      </div>
      {action.error && <p role="alert">{action.error.message}</p>}
      {options && (
        <Options
          dataset={dataset}
          all={all}
          health={h}
          settings={h.history[0]?.metrics.settings || h.defaults}
          save={action.mutate}
          busy={action.isPending}
        />
      )}
      {!run ? (
        <section className="card empty">
          <Activity />
          <h3>No saved results for this selection</h3>
          <p>
            {user.role === "analyst"
              ? "A steward or admin can run checks."
              : "Run checks to profile this version and identify issues."}
          </p>
        </section>
      ) : (
        <>
          <div className="qtabs">
            {["Overview", "Columns", "Issues", "Anomalies"].map((t) => (
              <button
                key={t}
                aria-pressed={t === tab}
                onClick={() => {
                  filter("");
                  show(t);
                }}
              >
                {t}
              </button>
            ))}
          </div>
          {tab === "Overview" ? (
            <Overview
              run={run}
              history={h.history}
              choose={(key) =>
                choose(h.history.find((r) => r.run_id === key)!.version, key)
              }
              drill={(k) => {
                filter(k);
                show("Issues");
              }}
            />
          ) : tab === "Columns" ? (
            <ColumnList dataset={dataset.id} run={run.run_id} />
          ) : (
            <Issues
              key={run.run_id + tab + dim}
              run={run}
              health={h}
              initial={dim}
              anomalies={tab === "Anomalies"}
            />
          )}
        </>
      )}
    </>
  );
}
