import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type Profile } from "./api";
import "./analytics.css";

type Metric = {
  unit: string;
  view: string;
  definition: string;
  grain: string;
  limitations: string;
  dimensions: string[];
};
type Plan = {
  metric: string;
  group: string;
  limit: number;
  filters: Record<string, string>;
  start?: string;
  end?: string;
};
type Row = Record<string, string | number | null>;
type Result = {
  state: "answered";
  id: string;
  metric: Metric;
  plan: Plan;
  rows: Row[];
  sql: string;
  parameters: Row;
  duration_ms: number;
};
type History = { id: string; plan: Plan; created_at: string };
const label = (s: string) => s.replaceAll("_", " ");
const examples = [
  "Missing price rate by system",
  "Freight by country",
  "Monthly procurement spend",
  "Which vendors have at least 20 shipments and more than 15% late deliveries?",
];
function format(v: Row[string], ratio = false) {
  if (v === null) return "—";
  return typeof v === "number"
    ? new Intl.NumberFormat("en-US", {
        style: ratio ? "percent" : "decimal",
        maximumFractionDigits: ratio ? 2 : 4,
      }).format(v)
    : v;
}
function download(rows: Row[]) {
  const keys = Object.keys(rows[0]);
  function escape(v: Row[string]) {
    let s = String(v ?? "");
    if (
      typeof v === "string" &&
      (/^\s*[=+\-@＝＋－＠]/.test(s) || /^[\t\r\n]/.test(s))
    )
      s = "'" + s;
    return '"' + s.replaceAll('"', '""') + '"';
  }
  const csv = [keys, ...rows.map((r) => keys.map((k) => r[k]))]
    .map((row) => row.map(escape).join(","))
    .join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([csv], { type: "text/csv;charset=utf-8" }),
  );
  a.download = "supplyguard.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
// Only bold and inline code are recognised. Everything else stays escaped text.
function Inline({ text }: { text: string }) {
  return (
    <>
      {text
        .split(/(\*\*[^*]+\*\*|[`][^`]+[`])/g)
        .map((s, i) =>
          s.startsWith("**") ? (
            <strong key={i}>{s.slice(2, -2)}</strong>
          ) : s.startsWith("\x60") ? (
            <code key={i}>{s.slice(1, -1)}</code>
          ) : (
            s
          ),
        )}
    </>
  );
}
function Trend({ rows, ratio }: { rows: Row[]; ratio: boolean }) {
  const ordered = [...rows]
    .filter((r) => r.month && r.value !== null)
    .sort((a, b) => String(a.month).localeCompare(String(b.month)));
  const vals = ordered.map((x) => Number(x.value));
  const min = Math.min(...vals),
    max = Math.max(...vals);
  if (!ordered.length) return <p>No dated values.</p>;
  const pts = ordered.map((r, i) => ({
    x: 16 + (548 * i) / Math.max(1, ordered.length - 1),
    y: 134 - (110 * (Number(r.value) - min)) / (max - min || 1),
    title: String(r.month) + " · " + format(r.value, ratio),
  }));
  return (
    <figure>
      <figcaption>
        {pts[0].title} → {pts[pts.length - 1].title}
      </figcaption>
      <svg
        role="img"
        aria-label="Monthly values in date order"
        viewBox="0 0 580 154"
      >
        <polyline
          fill="none"
          stroke="#0a7068"
          strokeWidth={3}
          points={pts.map((p) => p.x + "," + p.y).join(" ")}
        />
        {pts.map((p) => (
          <circle key={p.x} cx={p.x} cy={p.y} r={4} fill="#3b419b">
            <title>{p.title}</title>
          </circle>
        ))}
      </svg>
    </figure>
  );
}
function Answer({ result, user }: { result: Result; user: Profile }) {
  const { rows, metric, plan } = result;
  const [chart, showChart] = useState(false);
  const canChart =
    rows.length > 1 &&
    rows.some((r) => r.value !== null) &&
    (metric.unit !== "money" ||
      new Set(rows.map((r) => r.currency ?? r.freight_currency)).size === 1);
  const [vote, setVote] = useState("");
  const keys = Object.keys(rows[0] ?? {});
  const ratio = metric.unit === "ratio";
  const groups = (r: Row) =>
    [...new Set([plan.group, "currency", "freight_currency"])]
      .filter((k) => k && k in r)
      .map((k) => format(r[k]))
      .join(" · ");
  const max = Math.max(...rows.map((r) => Math.abs(Number(r.value))));
  const value = (r: Row) =>
    format(r.value, ratio) +
    (ratio || metric.unit === "money" || r.value === null
      ? ""
      : " " +
        (metric.unit === "pairs" && Number(r.value) === 1
          ? "pair"
          : metric.unit));
  const first = rows[0];
  async function feedback(helpful: boolean) {
    try {
      await api("analytics/" + result.id + "/feedback", { helpful }, user.csrf);
      setVote("Feedback saved.");
    } catch {
      setVote("Could not save feedback. Please try again.");
    }
  }
  return (
    <section className="sgAnswer" aria-live="polite">
      <span>
        {label(plan.metric)} · {result.duration_ms} ms · Up to {plan.limit} rows
      </span>
      <h2>
        {!first
          ? "No matching groups"
          : first.value === null
            ? "No usable value for this group"
            : (groups(first) ? groups(first) + " · " : "") + value(first)}
      </h2>
      {rows.length > 1 && (
        <p>First result in the selected order. Showing {rows.length} groups.</p>
      )}
      <p>
        <Inline text={"**" + metric.definition + "** " + metric.limitations} />
      </p>
      {canChart && (
        <button aria-pressed={chart} onClick={() => showChart(!chart)}>
          {chart ? "Show table" : "Show chart"}
        </button>
      )}
      {chart && plan.group === "month" && <Trend rows={rows} ratio={ratio} />}
      {chart &&
        plan.group !== "month" &&
        rows.slice(0, 10).map((r, i) => (
          <div className="sgBar" key={i}>
            <span>{groups(r)}</span>
            <div>
              <b
                style={{
                  width: (100 * Math.abs(Number(r.value))) / (max || 1) + "%",
                }}
              />
            </div>
            <strong>{value(r)}</strong>
          </div>
        ))}
      {chart && plan.group !== "month" && rows.length > 10 && (
        <small>Chart shows the first ten rows.</small>
      )}
      {first && (
        <>
          {!chart && (
            <div className="sgScroll">
              <table>
                <thead>
                  <tr>
                    {keys.map((k) => (
                      <th key={k}>
                        {k === "value" ? label(plan.metric) : label(k)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i}>
                      {keys.map((k) => (
                        <td key={k}>{format(r[k], ratio && k === "value")}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <button onClick={() => download(rows)}>Export CSV</button>{" "}
          <small>Raw values · ratios as fractions · missing values blank</small>
        </>
      )}
      <details>
        <summary>Source, filters and SQL</summary>
        <p>
          analytics.{metric.view} · {metric.grain}
        </p>
        <p>
          Dates include the start and exclude the end. A dash indicates missing
          data.
        </p>
        <pre>
          {result.sql}
          {"\n\n"}
          {JSON.stringify(result.parameters, null, 2)}
        </pre>
      </details>
      Was this useful? <button onClick={() => feedback(true)}>Yes</button>{" "}
      <button onClick={() => feedback(false)}>No</button> {vote}
    </section>
  );
}
export function Analytics({ user }: { user: Profile }) {
  const [dataset, setDataset] = useState("");
  const choices = useQuery({
    queryKey: ["op-list", user.org_id],
    queryFn: async () => {
      const all: {
        name: string;
        id: string;
        source: string;
        domain: string;
      }[] = [];
      for (;;) {
        const next = await api<typeof all>("datasets?offset=" + all.length);
        all.push(...next);
        if (next.length < 100) return all;
      }
    },
  });
  const starters: Record<string, string[]> = {
    Products: [
      "Total products",
      "Missing price rate by manufacturer",
      "Candidate duplicates",
    ],
    Shipments: [
      "Freight by country",
      "Average delay by mode",
      "Late delivery rate by vendor",
    ],
    Suppliers: ["Supplier issues", "Health score"],
    "Purchase orders": ["Monthly spend", "Spend by supplier"],
    Inventory: ["Affected inventory value", "Unresolved issues"],
  };
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result>();
  const [notice, setNotice] = useState("");
  const [context, setContext] = useState<{ id: string; plan: Plan }>();
  const history = useQuery({
    queryKey: ["analytics", user.email, user.org_id],
    queryFn: () => api<History[]>("analytics/history"),
  });
  const glossary = useQuery({
    queryKey: ["metric glossary"],
    queryFn: () => api<Record<string, Metric>>("analytics/glossary"),
  });
  async function ask(question: string) {
    setBusy(true);
    setNotice("");
    setResult(undefined);
    setQ(question);
    try {
      const answer = await api<
        | Result
        | { state: "denied" | "clarify" | "unavailable"; message: string }
      >(
        "analytics/ask",
        { question, previous: context?.id, dataset_id: dataset || undefined },
        user.csrf,
      );
      if (answer.state === "answered") {
        setResult(answer);
        setContext(answer);
        await history.refetch();
      } else setNotice(answer.message);
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="sgAnalytics">
      <h1>SQL copilot</h1>
      <p>
        Ask about your organisation’s data. Choose a metric below or try a
        sample question.
      </p>
      <label>
        Dataset scope
        <select
          disabled={busy}
          value={dataset}
          onChange={(e) => {
            setDataset(e.target.value);
            setResult(undefined);
            setContext(undefined);
            setNotice("");
            setQ("");
          }}
        >
          <option value="">All datasets</option>
          {choices.data?.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name} · {d.source}
            </option>
          ))}
        </select>
      </label>
      {choices.error && <p role="alert">{choices.error.message}</p>}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void ask(q);
        }}
      >
        <input
          aria-label="Business question"
          placeholder="Late delivery rate by vendor in 2024"
          maxLength={400}
          required
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <button disabled={busy || !q.trim()}>
          {busy ? "Checking…" : "Ask"}
        </button>
      </form>
      {context && (
        <p>
          Following up on {label(context.plan.metric)}{" "}
          {context.plan.group && "by " + label(context.plan.group)}{" "}
          <button
            disabled={busy}
            onClick={() => {
              setContext(undefined);
              setResult(undefined);
              setQ("");
              setNotice("");
            }}
          >
            Start over
          </button>
        </p>
      )}
      <div className="sgChips">
        {(context
          ? [
              "Break that down by " +
                (glossary.data?.[context.plan.metric]?.dimensions.includes(
                  "country",
                )
                  ? "country"
                  : "system"),
              ...(context.plan.group ? ["Top five"] : []),
              ...(context.plan.start ? ["Previous period"] : []),
            ]
          : (starters[
              choices.data?.find((d) => d.id === dataset)?.domain ?? ""
            ] ?? examples)
        ).map((s) => (
          <button disabled={busy} key={s} onClick={() => ask(s)}>
            {s}
          </button>
        ))}
      </div>
      {notice && <p role="alert">{notice}</p>}
      {result && <Answer key={result.id} user={user} result={result} />}
      <details>
        <summary>Recent answers</summary>
        {history.data?.length
          ? history.data.map((h) => (
              <p key={h.id}>
                <button
                  disabled={busy}
                  onClick={() => {
                    setDataset("");
                    setContext(h);
                    setResult(undefined);
                    setQ("");
                    setNotice("");
                  }}
                >
                  Continue
                </button>{" "}
                {label(h.plan.metric)}{" "}
                {h.plan.group && "by " + label(h.plan.group)} ·{" "}
                {new Date(h.created_at).toLocaleString()}
              </p>
            ))
          : "No recent answers."}
      </details>
      <details>
        <summary>Metric glossary · v1</summary>
        <p>
          Use YYYY or YYYY-MM for dates and double quotes for filters, such as
          country="India".
        </p>
        {Object.entries(glossary.data ?? {}).map(([k, m]) => (
          <p key={k}>
            <strong>{label(k)}</strong> · {m.definition} Group by{" "}
            {m.dimensions.map(label).join(", ")}.
          </p>
        ))}
      </details>
    </div>
  );
}
