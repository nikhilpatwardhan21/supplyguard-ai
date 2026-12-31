import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { GitCompareArrows, ChevronDown } from "lucide-react";
import { api, type Profile } from "./api";
import "./matching.css";
import { Launch } from "./Approvals";
type Dataset = {
  id: string;
  name: string;
  source: string;
  origin: string;
  version: number;
  domain: string;
};
type Run = {
  id: string;
  created_at: string;
  details: {
    left: string;
    right: string;
    version: number;
    target_version: number;
    mode: string;
    total: number;
    seconds: number;
  };
};
type Product = Record<string, string | null>;
type Candidate = {
  id: string;
  source: Product;
  target: Product;
  score: number;
  state: string;
  evidence: {
    rank: number;
    methods: Record<string, number>;
    features: Record<string, number>;
    label: string;
  };
};
const states = ["Investigate", "Merge review", "Distinct", "Deferred"];
const percent = (v: number) => (100 * v).toFixed(1) + "%";
function Pair({
  c,
  review,
  busy,
  feedback,
  semantic,
}: {
  c: Candidate;
  review?: (id: string, state: string) => void;
  busy: boolean;
  feedback?: { saving: boolean; error?: string; decision: string };
  semantic: boolean;
}) {
  const f = c.evidence.features;
  const tags = [
    f.model && "Same model code",
    f.capacity && "Shared capacity",
    f.manufacturer && "Same manufacturer",
    f.unit && "Same unit",
    f.brand && "Brand token agrees",
  ];
  const warnings = [
    f.conflict && "Model codes differ",
    f.capacity_conflict && "Capacities differ",
    f.unit_conflict && "Units differ",
    f.price_gap > 0.25 && "Price gap over 25%",
    !f.missing_maker && !f.manufacturer && "Manufacturers differ",
  ];
  const missing = [
    f.missing_model && "Model code",
    f.missing_price && "Comparable price",
    f.missing_description && "Description",
    f.missing_maker && "Manufacturer",
  ];
  const [open, toggle] = useState(false);
  return (
    <div className="pair">
      <button
        className="pairHead"
        aria-expanded={open}
        onClick={() => toggle(!open)}
      >
        <span>
          <b>{c.source.name}</b>
          <small>{c.source.sku}</small>
        </span>
        <span>
          <b>{c.target.name}</b>
          <small>{c.target.sku}</small>
        </span>
        <span>
          <strong>{c.evidence.label}</strong>
          <small>
            Score {c.score.toFixed(3)} · #{c.evidence.rank}
          </small>
        </span>
        <span>{c.state}</span>
        <ChevronDown size={17} />
      </button>
      {open && (
        <div className="proof">
          <h3>Comparison evidence</h3>
          <div className="signals">
            {tags.map((t) => (t ? <span key={t}>{t}</span> : null))}
            {warnings.map((t) =>
              t ? (
                <span key={t} className="warn">
                  {t}
                </span>
              ) : null,
            )}
          </div>
          {missing.some(Boolean) && (
            <p>Unavailable · {missing.filter(Boolean).join(", ")}</p>
          )}
          <div className="aligned">
            <b>Field</b>
            <b>Source</b>
            <b>Candidate</b>
          </div>
          {Array.from(
            new Set([
              "name",
              "sku",
              "manufacturer",
              "description",
              "price",
              "currency",
              "unit",
              ...Object.keys(c.source),
              ...Object.keys(c.target),
            ]),
          ).map((k) => (
            <div className="aligned" key={k}>
              <b>{k}</b>
              <span>{c.source[k] || "—"}</span>
              <span>{c.target[k] || "—"}</span>
            </div>
          ))}
          <h4>Similarity</h4>
          <div className="signals">
            {Object.entries({
              "Token overlap": f.jaccard,
              "Token sort": f.sort,
              "Token set": f.set,
              "Character TF-IDF": f.tfidf,
              ...(semantic ? { MiniLM: f.semantic } : {}),
              ...(!f.missing_price ? { "Price gap": f.price_gap } : {}),
              ...(!f.missing_description
                ? { "Description overlap": f.description }
                : {}),
            }).map(([k, v]) => (
              <span key={k}>
                {k} {percent(v)}
              </span>
            ))}
          </div>
          <h4>Retrieval ranks</h4>
          <p>
            {Object.entries(c.evidence.methods)
              .map(([k, v]) => k + " #" + v)
              .join(" · ")}
          </p>
          {review && (
            <>
              <Launch kind="match" id={c.id} />
              <h4>Reviewer decision</h4>
              <div className="reviewFeedback" role="status">
                <b>
                  {feedback?.saving
                    ? "Saving " + feedback.decision + "…"
                    : c.state === "Pending"
                      ? "Pending review"
                      : "Saved decision · " + c.state}
                </b>
                <p>
                  {c.state === "Investigate"
                    ? "Flagged for investigation. Choose Open investigation to gather evidence and start review."
                    : c.state === "Merge review"
                      ? "Flagged for merge review. Choose Open investigation to compare fields before approval."
                      : c.state === "Distinct"
                        ? "Marked as separate products."
                        : c.state === "Deferred"
                          ? "Set aside for later review."
                          : "Choose a status for this pair. No records will be merged."}
                </p>
              </div>
              {feedback?.error && (
                <p role="alert">
                  Could not save this decision. {feedback.error}
                </p>
              )}
              <div className="decisions">
                {states.map((t) => (
                  <button
                    key={t}
                    aria-pressed={c.state === t}
                    disabled={busy || c.state === t}
                    onClick={() => review(c.id, t)}
                  >
                    {t === "Distinct"
                      ? "Mark distinct"
                      : t === "Deferred"
                        ? "Defer"
                        : t}
                  </button>
                ))}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
function Results({ run, user }: { run: Run; user: Profile }) {
  const [stage, status] = useState(""),
    [label, band] = useState(""),
    [search, find] = useState(""),
    [offset, page] = useState(0);
  const params = new URLSearchParams({
    run_id: run.id,
    stage,
    label,
    search,
    offset: String(offset),
  });
  const q = useQuery({
    queryKey: ["pairs", params.toString()],
    queryFn: () =>
      api<{ items: Candidate[]; more: boolean }>("matches?" + params),
  });
  const cache = useQueryClient();
  const review = useMutation({
    mutationFn: ({ id, state }: { id: string; state: string }) =>
      api<{ state: string }>("matches/" + id + "/review", { state }, user.csrf),
    onSuccess: ({ state }, { id }) => {
      cache.setQueryData<typeof q.data>(
        ["pairs", params.toString()],
        (old) =>
          old && {
            ...old,
            items: old.items.map((c) => (c.id === id ? { ...c, state } : c)),
          },
      );
      void cache.invalidateQueries({ queryKey: ["pairs"] });
    },
  });
  const d = run.details;
  return (
    <section className="matchList">
      <div className="heading">
        <h3>{d.total.toLocaleString()} candidate pairs</h3>
        <b>
          {d.mode} · {d.seconds}s
        </b>
      </div>
      <p>
        Scores rank suggestions for review. A strong suggestion can still be
        wrong.
      </p>
      <div className="matchFilters">
        <input
          maxLength={100}
          aria-label="Find product"
          placeholder="Search SKU or name"
          value={search}
          onChange={(e) => {
            find(e.target.value);
            page(0);
          }}
        />
        <select
          aria-label="Match strength"
          value={label}
          onChange={(e) => {
            band(e.target.value);
            page(0);
          }}
        >
          <option value="">All strengths</option>
          {["Strong", "Ambiguous", "Likely distinct"].map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
        <select
          aria-label="Review status"
          value={stage}
          onChange={(e) => {
            status(e.target.value);
            page(0);
          }}
        >
          <option value="">All statuses</option>
          {["Pending", ...states].map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
      </div>
      {review.variables &&
        !q.data?.items.some((c) => c.id === review.variables?.id) &&
        (review.error ? (
          <p role="alert">{review.error.message}</p>
        ) : (
          review.isSuccess && (
            <p role="status" className="reviewFeedback">
              Saved decision · {review.data.state}. The pair is outside this
              view.
            </p>
          )
        ))}
      {q.error ? (
        <p role="alert">{q.error.message}</p>
      ) : !q.data ? (
        <p>Loading candidates…</p>
      ) : (
        <>
          <div className="pairHead colHead">
            <span>Source</span>
            <span>Candidate</span>
            <span>Strength</span>
            <span>Review status</span>
          </div>
          {!q.data.items.length && <p>No matching pairs.</p>}
          {q.data.items.map((c) => (
            <Pair
              key={c.id}
              c={c}
              semantic={d.mode.includes("MiniLM")}
              busy={review.isPending}
              feedback={
                review.variables?.id === c.id
                  ? {
                      saving: review.isPending,
                      error: review.error?.message,
                      decision: review.variables.state,
                    }
                  : undefined
              }
              review={
                user.role === "analyst"
                  ? undefined
                  : (id, state) => review.mutate({ id, state })
              }
            />
          ))}
          <div className="heading decisions">
            <button disabled={!offset} onClick={() => page(offset - 20)}>
              Previous
            </button>{" "}
            Page {offset / 20 + 1}
            <button disabled={!q.data.more} onClick={() => page(offset + 20)}>
              Next
            </button>
          </div>
        </>
      )}
    </section>
  );
}
export function Matching({ user }: { user: Profile }) {
  const [left, choose] = useState(""),
    [right, target] = useState(""),
    [id, select] = useState("");
  const catalogues = useQuery({
    queryKey: ["products", user.org_id],
    queryFn: async () => {
      const all: Dataset[] = [];
      for (;;) {
        const batch = await api<Dataset[]>("datasets?offset=" + all.length);
        all.push(...batch);
        if (batch.length < 100)
          return all.filter((x) => x.domain === "Products");
      }
    },
  });
  const runs = useQuery({
    queryKey: ["match-runs", user.org_id],
    queryFn: () => api<Run[]>("match-runs"),
  });
  const run = runs.data?.find((x) => x.id === id) || runs.data?.[0];
  const all = catalogues.data || [];
  const a =
    all.find((x) => x.id === left) ||
    all.find((x) => all.some((y) => y.id !== x.id && y.origin === x.origin)) ||
    all[0];
  const others = all.filter((x) => x.id !== a?.id && x.origin === a?.origin);
  const b = others.find((x) => x.id === right) || others[0];
  const compare = useMutation({
    mutationFn: () =>
      api<{ id: string }>(
        "datasets/" + a.id + "/match",
        { target: b.id, version: a.version, target_version: b.version },
        user.csrf,
      ),
    onSuccess: async (r) => {
      await runs.refetch();
      select(r.id);
    },
  });
  const option = (x: Dataset) => (
    <option value={x.id} key={x.id}>
      {x.name} · {x.source} · v{x.version}
    </option>
  );
  const err = compare.error || catalogues.error || runs.error;
  return (
    <div className="matching">
      <h1>Product matching</h1>
      <p>
        Compare accepted records across two product catalogues. Review up to 20
        candidates per source product.
      </p>
      {user.role !== "analyst" && catalogues.data && (
        <div className="card">
          {a && b ? (
            <>
              <div className="matchSetup">
                <label>
                  Source catalogue
                  <select
                    value={a.id}
                    onChange={(e) => {
                      choose(e.target.value);
                      target("");
                    }}
                  >
                    {all.map(option)}
                  </select>
                </label>
                <label>
                  Compare with
                  <select value={b.id} onChange={(e) => target(e.target.value)}>
                    {others.map(option)}
                  </select>
                </label>
                <button
                  className="primary"
                  disabled={compare.isPending}
                  onClick={() => compare.mutate()}
                >
                  <GitCompareArrows size={17} />
                  {compare.isPending ? "Comparing…" : "Find matches"}
                </button>
              </div>
              <p>
                Latest versions · {a.origin} · Up to 2,000 accepted rows per
                catalogue
              </p>
            </>
          ) : (
            <>
              <p>Import two Products datasets with the same origin to start.</p>
              <Link className="text-link" to="/datasets">
                Open datasets
              </Link>
            </>
          )}
        </div>
      )}
      {err && <p role="alert">{err.message}</p>}
      {compare.isPending ? (
        <section role="status" className="card empty">
          <GitCompareArrows />
          <h3>Comparing catalogues…</h3>
          <p>
            Finding products and checking model codes, capacities and
            descriptions.
          </p>
        </section>
      ) : run ? (
        <>
          <label>
            Saved comparisons
            <select value={run.id} onChange={(e) => select(e.target.value)}>
              {runs.data?.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.details.left} v{r.details.version} → {r.details.right} v
                  {r.details.target_version} ·{" "}
                  {new Date(r.created_at).toLocaleString()}
                </option>
              ))}
            </select>
          </label>
          <Results key={run.id} run={run} user={user} />
        </>
      ) : (
        runs.data && (
          <div className="card empty">
            <GitCompareArrows />
            <h3>No saved comparisons</h3>
            <p>Completed comparisons will appear here.</p>
          </div>
        )
      )}
    </div>
  );
}
