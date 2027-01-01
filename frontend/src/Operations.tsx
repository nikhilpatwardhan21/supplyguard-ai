import { useState, type ReactNode } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, type Profile } from "./api";
import "./operations.css";

type Version = {
  id: string;
  vid: string;
  name: string;
  source: string;
  domain: string;
  version: number;
  origin: string;
  created_at: string;
  score: number | null;
  issues: number | null;
  change: number | null;
  comparable: boolean;
  total: number;
  rejected: number;
  state: string;
  severity: Record<string, number> | null;
};
type Trend = Pick<
  Version,
  "name" | "created_at" | "version" | "score" | "issues" | "id"
>;
type Overview = {
  versions: Version[];
  trends: Trend[];
  suppliers: [string, number][];
  rules: [string, number][];
  totals: Record<string, number | null>;
};
type Span = {
  id: number;
  stage: string;
  name: string | null;
  started_at: string;
  ended_at: string;
  duration_ms: number;
  processed: number;
  rejected: number;
  category: string;
  status: string;
  summary: string;
  next_action: string;
  request_id: string;
  dataset_id: string;
};
type Diagnostics = {
  events: Span[];
  audit: {
    action: string;
    created_at: string;
    actor_id: string;
    entity_id: string;
  }[];
  settings: Record<string, string | number>;
  evaluation: {
    matching?: {
      reference?: boolean;
      version: string;
      at: string;
      links: number;
      hits: Record<string, Record<string, number>>;
      models: Record<
        string,
        { tn_fp_fn_tp: number[]; brier: number; end_f1: number }
      >;
    };
    copilot?: {
      version: string;
      at: string;
      summary: Record<string, number | string | null>;
      failures: { question: string; expected: string; actual: string }[];
    };
  };
};
const fmt = (v: number | null) =>
  v == null
    ? "—"
    : Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 });
const stamp = (s: string) => new Date(s).toLocaleString();
function Grid({ labels, rows }: { labels: string[]; rows: ReactNode[][] }) {
  return rows.length ? (
    <div className="opScroll" tabIndex={0}>
      <table>
        <thead>
          <tr>
            {labels.map((l) => (
              <th key={l}>{l}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((x, j) => (
                <td key={j}>{x}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ) : (
    <p>No records in this selection.</p>
  );
}
function Bars({ values }: { values: [string, number][] }) {
  const max = Math.max(1, ...values.map((x) => x[1]));
  return values.length ? (
    <>
      {values.map(([name, n]) => (
        <div key={name} className="opBar">
          <span>{name}</span>
          <progress max={max} value={n} aria-label={name} />
          <b>{fmt(n)}</b>
        </div>
      ))}
    </>
  ) : (
    <p>No findings to display.</p>
  );
}
function Impact({
  totals,
  user,
}: {
  totals: Overview["totals"];
  user: Profile;
}) {
  const [values, set] = useState({
    records: "10000",
    manual: "2",
    assisted: "0.5",
    hourly: "300",
    operating: "0",
  });
  const labels = {
    records: "Reviews in period",
    manual: "Manual minutes per review",
    assisted: "Assisted minutes per review",
    hourly: "Hourly labour cost (INR)",
    operating: "Extra operating costs (INR)",
  };
  const ready = Object.values(values).every((x) => x !== "" && Number(x) >= 0);
  const result = useQuery({
    queryKey: ["estimate", values, user.email],
    queryFn: () =>
      api<Record<string, number>>("operations/estimate", values, user.csrf),
    enabled: ready,
  });
  const r = result.data;
  return (
    <section className="opCard">
      <h2>Business impact</h2>
      <p>
        Recorded activity for the selected imports. Elapsed resolution includes
        waiting time. Active labour time is unavailable.
      </p>
      <Grid
        labels={[
          "Reviewed source rows",
          "Candidate pairs",
          "Confirmed pairs",
          "Corrections",
          "Mean resolution (min)",
        ]}
        rows={[
          [
            totals.reviewed,
            totals.candidates,
            totals.confirmed,
            totals.corrections,
            totals.minutes,
          ].map(fmt),
        ]}
      />
      <h3>What if review time changes?</h3>
      <p>
        Illustrative assumptions for one period. These estimates are separate
        from affected inventory value and realised savings.
      </p>
      <div className="opFields">
        {(Object.keys(labels) as (keyof typeof labels)[]).map((k) => (
          <label key={k}>
            {labels[k]}
            <input
              type="number"
              min="0"
              step={k === "records" ? 1 : 0.01}
              value={values[k]}
              onChange={(e) => set({ ...values, [k]: e.target.value })}
            />
          </label>
        ))}
      </div>
      <button
        onClick={() =>
          set({ ...values, records: String(totals.reviewed ?? 0) })
        }
      >
        Use reviewed row count
      </button>
      {!ready || result.error ? (
        <p role="alert">Use non-negative values and a whole review count.</p>
      ) : r ? (
        <div className="opNote" aria-live="polite">
          <strong>Net estimate · INR {fmt(r.net)}</strong>
          <p>
            Manual {fmt(r.manual_hours)} h · Assisted {fmt(r.assisted_hours)} h
          </p>
          <div>
            {values.records} × ({values.manual} − {values.assisted}) ÷ 60 ={" "}
            {fmt(r.hours)} hours saved
          </div>
          <div>
            Hours saved × INR {values.hourly} = INR {fmt(r.gross)} gross
          </div>
          <div>
            Gross − INR {values.operating} = INR {fmt(r.net)} net
          </div>
          <small>
            Calculations use unrounded hours. Negative values represent
            additional cost.
          </small>
        </div>
      ) : (
        <p>Calculating…</p>
      )}
    </section>
  );
}
function Evaluation({ data }: { data: Diagnostics["evaluation"] }) {
  const m = data.matching,
    c = data.copilot;
  return (
    <section className="opCard">
      <h2>Evaluation results</h2>
      <p>
        Shared benchmarks · File timestamps indicate the saved run. These are
        independent of workspace data.
      </p>
      {m ? (
        <>
          <h3>
            Abt–Buy matching {m.reference && "(Phase 4 reference)"} ·{" "}
            {stamp(m.at)} · {m.version}
          </h3>
          <Grid
            labels={[
              "Model",
              "True negative",
              "False positive",
              "False negative",
              "True positive",
              "End F1",
              "Brier score",
            ]}
            rows={Object.entries(m.models).map(([k, v]) => [
              k,
              ...v.tn_fp_fn_tp,
              v.end_f1.toFixed(4),
              v.brier.toFixed(4),
            ])}
          />
          <p>
            Lower Brier scores indicate less probability error. Retrieval recall
            shows the share of {m.links} known pairs found at each depth.
          </p>
          <Grid
            labels={[
              "Method",
              "Recall curve",
              "K = 1",
              "K = 5",
              "K = 10",
              "K = 20",
            ]}
            rows={Object.entries(m.hits).map(([k, v]) => {
              const pts = [1, 5, 10, 20].map((x) => (100 * v[x]) / m.links);
              return [
                k,
                <svg width="130" height="46" aria-label={k + " recall"}>
                  <polyline
                    fill="none"
                    stroke="#08786e"
                    strokeWidth="3"
                    points={pts
                      .map((y, i) => [3 + i * 40, 43 - y * 0.4].join(","))
                      .join(" ")}
                  />
                </svg>,
                ...pts.map((n) => fmt(n) + "%"),
              ];
            })}
          />
        </>
      ) : (
        <p>
          Matching report unavailable. Run evaluate_matches.py to generate it.
        </p>
      )}
      {c ? (
        <>
          <h3>
            Offline copilot · {stamp(c.at)} · {c.version}
          </h3>
          <p>
            {c.summary.questions} questions ·{" "}
            {fmt(Number(c.summary.supported_accuracy) * 100)}% supported
            accuracy · {fmt(Number(c.summary.p95_ms))} ms P95
          </p>
          {c.failures.length ? (
            <Grid
              labels={["Failed benchmark question", "Expected", "Actual"]}
              rows={c.failures.map((x) => [x.question, x.expected, x.actual])}
            />
          ) : (
            <p>No failed benchmark questions in this report.</p>
          )}
        </>
      ) : (
        <p>Run the analytics benchmark to generate the copilot report.</p>
      )}
    </section>
  );
}
function Connector({ user }: { user: Profile }) {
  const cache = useQueryClient();
  const action = useMutation({
    mutationFn: ({ revision, fail }: { revision: number; fail: boolean }) =>
      api<{ state: string; version: number }>(
        "operations/erp",
        { revision, simulate_failure: fail },
        user.csrf,
      ),
    onSettled: () => cache.invalidateQueries(),
  });
  return (
    <section className="opCard">
      <h2>Simulated ERP connector</h2>
      <p>
        Synthetic materials only. The first version has a missing price. The
        second provides a corrected source file. No live ERP credentials or
        connection.
      </p>
      <details>
        <summary>Field mapping</summary>MATNR → SKU · MAKTX → Name · STPRS →
        Price · WAERS → Currency · MEINS → Unit
      </details>
      {user.role !== "analyst" ? (
        <div className="opActions">
          <button
            disabled={action.isPending}
            onClick={() => action.mutate({ revision: 1, fail: true })}
          >
            Simulate outage
          </button>
          <button
            disabled={action.isPending}
            onClick={() => action.mutate({ revision: 1, fail: false })}
          >
            {action.isError ? "Retry import" : "Import version 1"}
          </button>
          <button
            disabled={action.isPending}
            onClick={() => action.mutate({ revision: 2, fail: false })}
          >
            Import version 2
          </button>
        </div>
      ) : (
        <p>Ask a steward to run this import.</p>
      )}
      {action.error && <p role="alert">{action.error.message}</p>}
      {action.data && (
        <p role="status">
          {action.data.state} · Version {action.data.version}
        </p>
      )}
    </section>
  );
}
function Events({ events }: { events: Span[] }) {
  return (
    <section className="opCard">
      <h2>Pipeline diagnostics</h2>
      <p>
        Newest first. Expand a stage for timing, failure details and recovery
        steps. Counts refer to rows or pairs processed in that stage.
      </p>
      {!events.length && <p>No stage activity recorded yet.</p>}
      {events.map((e) => (
        <details key={e.id}>
          <summary>
            <span className={e.status === "Complete" ? "opPass" : "opWarn"}>
              {e.status}
            </span>{" "}
            {e.stage} · {e.name || "Workspace"} · {fmt(e.duration_ms)} ms
          </summary>
          <p>
            {stamp(e.started_at)} → {stamp(e.ended_at)} · {e.processed}{" "}
            processed · {e.rejected} rejected
          </p>
          <strong>
            {e.category} {e.summary}
          </strong>
          <p>{e.next_action}</p>
          <small>Request {e.request_id}</small>
          {e.status !== "Complete" && e.stage !== "ERP connector" && (
            <p>
              <Link
                to={
                  e.stage === "SQL execution"
                    ? "/analytics"
                    : e.stage === "Remediation"
                      ? "/approvals"
                      : [
                            "Retrieval",
                            "Classification",
                            "Embeddings",
                            "Model loading",
                          ].includes(e.stage)
                        ? "/matching"
                        : [
                              "Quality analysis",
                              "Scoring",
                              "Anomaly detection",
                            ].includes(e.stage)
                          ? "/quality?dataset=" + e.dataset_id
                          : "/datasets?upload=1"
                }
              >
                Open workflow to retry
              </Link>
            </p>
          )}
        </details>
      ))}
    </section>
  );
}
export function Operations({
  user,
  diagnostics = false,
}: {
  user: Profile;
  diagnostics?: boolean;
}) {
  const [dataset, setDataset] = useState(""),
    [since, start] = useState(""),
    [until, end] = useState("");
  const args = new URLSearchParams();
  if (dataset) args.set("dataset", dataset);
  if (since) args.set("since", since);
  if (until) args.set("until", until);
  const scope = args.toString();
  const cache = useQueryClient();
  const summary = useQuery({
    queryKey: ["overview", user.org_id, scope],
    queryFn: () => api<Overview>("operations/overview?" + scope),
    enabled: !diagnostics,
  });
  const feeds = useQuery({
    queryKey: ["ops", user.org_id, user.email],
    queryFn: () => api<Diagnostics>("operations/diagnostics"),
  });
  const list = useQuery({
    queryKey: ["op-list", user.org_id],
    queryFn: async () => {
      const all: Pick<Version, "id" | "name" | "source">[] = [];
      for (;;) {
        const page = await api<typeof all>("datasets?offset=" + all.length);
        all.push(...page);
        if (page.length < 100) return all;
      }
    },
    enabled: !diagnostics,
  });
  const d = summary.data,
    info = feeds.data;
  const analyse = useMutation({
    mutationFn: (v: Version) =>
      api(
        "datasets/" + v.id + "/analyse?version=" + v.version,
        null,
        user.csrf,
      ),
    onSettled: () => cache.invalidateQueries(),
  });
  const manage = user.role !== "analyst";
  const error = summary.error || feeds.error || list.error;
  const current =
    d?.versions.filter((v, i, a) => a.findIndex((u) => u.id === v.id) === i) ??
    [];
  return (
    <div className="op">
      <div className="heading">
        <h1>{diagnostics ? "Operations" : "Overview"}</h1>
        <div className="opActions">
          <button onClick={() => cache.invalidateQueries()}>Refresh</button>
          {!diagnostics && manage && (
            <Link className="opMain" to="/datasets?upload=1">
              Upload data
            </Link>
          )}
        </div>
      </div>
      {error && (
        <p role="alert">
          {error.message}{" "}
          <button onClick={() => cache.invalidateQueries()}>Retry</button>
        </p>
      )}
      {diagnostics ? (
        <>
          <Connector user={user} />
          {info ? (
            <>
              <Events events={info.events} />
              <section className="opCard">
                <h2>Audit history</h2>
                <Grid
                  labels={["Time", "Action", "Actor ID", "Entity ID"]}
                  rows={info.audit.map((a) => [
                    stamp(a.created_at),
                    a.action,
                    a.actor_id,
                    a.entity_id,
                  ])}
                />
              </section>
              <Evaluation data={info.evaluation} />
              <section className="opCard">
                <h2>Workspace settings</h2>
                <Grid
                  labels={["Setting", "Current value"]}
                  rows={Object.entries(info.settings)}
                />
              </section>
            </>
          ) : (
            !error && <p>Loading operations…</p>
          )}
        </>
      ) : (
        <>
          <div className="opFields">
            <label>
              Dataset
              <select
                value={dataset}
                onChange={(e) => setDataset(e.target.value)}
              >
                <option value="">All datasets</option>
                {list.data?.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name} · {v.source}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Uploaded from
              <input
                type="date"
                value={since}
                onChange={(e) => start(e.target.value)}
              />
            </label>
            <label>
              Through
              <input
                type="date"
                value={until}
                onChange={(e) => end(e.target.value)}
              />
            </label>
          </div>
          {d ? (
            <>
              <p>
                Latest import per dataset in the selected UTC dates. Health is
                the mean of available scores. A dash indicates missing evidence.
              </p>
              <div className="opTiles">
                {[
                  ["Health score", "score", "/quality"],
                  ["Total records", "total", "/datasets"],
                  ["Active issues", "issues", "/quality"],
                  ["Candidate pairs", "candidates", "/matching"],
                  ["Severe anomalies", "severe", "/quality"],
                  ["Pending approvals", "pending", "/approvals"],
                ].map(([label, key, path]) => (
                  <Link
                    key={key}
                    to={path + (dataset ? "?dataset=" + dataset : "")}
                  >
                    <span>{label}</span>
                    <strong>{fmt(d.totals[key])}</strong>
                  </Link>
                ))}
              </div>
              <section className="opCard">
                <div className="heading">
                  <h2>Source health</h2>
                  <a href={"/api/v1/operations/quality.csv?" + scope}>
                    Export quality report
                  </a>
                </div>
                {analyse.error && <p role="alert">{analyse.error.message}</p>}
                {!current.length ? (
                  <p>
                    No imports in this range.{" "}
                    <Link to="/datasets">View datasets</Link> or{" "}
                    <Link to="/operations">try the simulated ERP feed</Link>.
                  </p>
                ) : (
                  <Grid
                    labels={[
                      "Dataset / source",
                      "Status",
                      "Rows",
                      "Health",
                      "Open checks",
                    ]}
                    rows={current.map((v) => [
                      <Link to={"/datasets?dataset=" + v.id}>
                        {v.name}
                        <small>
                          {v.source} · v{v.version} · {v.origin}
                        </small>
                      </Link>,
                      v.state,
                      fmt(v.total),
                      fmt(v.score),
                      <div className="opActions">
                        <Link
                          to={
                            "/quality?dataset=" + v.id + "&version=" + v.version
                          }
                        >
                          Inspect
                        </Link>
                        {manage && (
                          <button
                            disabled={analyse.isPending}
                            onClick={() => analyse.mutate(v)}
                          >
                            {analyse.isPending &&
                            analyse.variables?.vid === v.vid
                              ? "Checking…"
                              : "Analyse"}
                          </button>
                        )}
                      </div>,
                    ])}
                  />
                )}
              </section>
              <div className="opPair">
                <section className="opCard">
                  <h2>Active rule failures</h2>
                  <Bars values={d.rules} />
                </section>
                <section className="opCard">
                  <h2>Affected suppliers</h2>
                  <Bars values={d.suppliers} />
                </section>
              </div>
              <section className="opCard">
                <h2>Version comparison</h2>
                <p>
                  Change in health points from the previous version within this
                  selection. Check population and settings before interpreting a
                  change.
                </p>
                <Grid
                  labels={[
                    "Dataset",
                    "Version",
                    "Uploaded",
                    "Rejected",
                    "Issues",
                    "Score",
                    "Change",
                    "Comparable",
                  ]}
                  rows={d.versions.map((v) => [
                    v.name,
                    v.version,
                    stamp(v.created_at),
                    v.rejected,
                    fmt(v.issues),
                    fmt(v.score),
                    fmt(v.change),
                    v.change === null
                      ? "—"
                      : v.comparable
                        ? "Yes"
                        : "Check scope",
                  ])}
                />
              </section>
              <section className="opCard">
                <h2>Saved health trend</h2>
                <Grid
                  labels={["Scan", "Dataset", "Version", "Issues", "Health"]}
                  rows={d.trends.map((t) => [
                    stamp(t.created_at),
                    t.name,
                    t.version,
                    fmt(t.issues),
                    <>
                      {t.score != null && (
                        <progress
                          aria-label="Health"
                          max={100}
                          value={t.score}
                        />
                      )}{" "}
                      {fmt(t.score)}
                    </>,
                  ])}
                />
              </section>
              <section className="opCard">
                <div className="heading">
                  <h2>Recent jobs</h2>
                  <Link to="/operations">Open diagnostics</Link>
                </div>
                <Grid
                  labels={["Started", "Stage", "Status", "Duration"]}
                  rows={(info?.events ?? [])
                    .filter(
                      (e) =>
                        (!dataset || e.dataset_id === dataset) &&
                        (!since || e.started_at.slice(0, 10) >= since) &&
                        (!until || e.started_at.slice(0, 10) <= until),
                    )
                    .slice(0, 5)
                    .map((e) => [
                      stamp(e.started_at),
                      e.stage,
                      e.status,
                      fmt(e.duration_ms) + " ms",
                    ])}
                />
              </section>
              <Impact user={user} totals={d.totals} />
            </>
          ) : (
            !error && <p>Loading overview…</p>
          )}
        </>
      )}
    </div>
  );
}
