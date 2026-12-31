import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, ChevronRight } from "lucide-react";
import { api, type Profile } from "./api";
import "./approvals.css";

type Fields = Record<string, string | null>;
type RecordView = {
  dataset: string;
  domain: string;
  source: string;
  line: string;
  revision: number;
  fields: Fields;
  models: string[];
  base: string | null;
  version: number;
  id: string;
};
type Summary = {
  id: string;
  state: string;
  epoch: number;
  type: string;
  dataset: string;
  updated_at: string;
  severity: string;
};
type Snapshot = {
  subject: string;
  type: string;
  model: string;
  score?: number;
  before_score?: string;
  severity: string;
  records: RecordView[];
  report?: {
    observations: string[];
    supporting: string[];
    conflicts: string[];
    suspected_cause: string;
    recommendation: string;
    limitations: string[];
    mode: string;
  };
  proposed: Fields;
  validation: string;
  changes: Record<string, string>;
  canonical?: string;
  facts: Record<string, unknown>;
  impact: { records: number; datasets: number };
  final?: { fields: Fields; revision: number }[];
  metrics?: { dataset: string; score: number | null; issues: number }[];
};
type Case = {
  id: string;
  thread_id: string;
  epoch: number;
  state: string;
  snapshot: Snapshot;
  steps: {
    step: string;
    created_at: string;
    evidence: {
      state: string;
      ms: number;
      actor: string;
      notes?: string;
      tools?: string[];
      original?: Fields[];
      proposed?: Fields;
      final?: unknown;
    };
  }[];
};
export function Launch({ kind, id }: { kind: "match" | "issue"; id: string }) {
  const cache = useQueryClient(),
    go = useNavigate();
  const user = cache.getQueryData<Profile>(["me"]);
  const m = useMutation({
    mutationFn: () =>
      api<Case>("investigations/" + kind + "/" + id, {}, user?.csrf),
    onSuccess: (r) => {
      cache.invalidateQueries({ queryKey: ["approvals"] });
      go("/approvals?id=" + r.id);
    },
  });
  if (!user || user.role === "analyst") return null;
  return (
    <div className="launch">
      <button
        className="primary"
        disabled={m.isPending}
        onClick={() => m.mutate()}
      >
        <ClipboardCheck size={16} />
        {m.isPending
          ? "Gathering evidence…"
          : kind === "issue"
            ? "Investigate issue"
            : "Open investigation"}
      </button>
      {m.error && <p role="alert">{m.error.message}</p>}
    </div>
  );
}

export function Approvals({ user }: { user: Profile }) {
  const [params, set] = useSearchParams(),
    id = params.get("id");
  const [filter, select] = useState("");
  const q = useQuery({
    queryKey: ["approvals", user.org_id],
    queryFn: () => api<Summary[]>("approvals"),
  });
  const d = useQuery({
    queryKey: ["case", id],
    queryFn: () => api<Case>("investigations/" + id + "/steps"),
    enabled: !!id,
  });
  if (id)
    return (
      <div className="approvals">
        <button className="text-link" onClick={() => set({})}>
          ← Approval queue
        </button>
        {d.data ? (
          <Workspace key={id + d.data.epoch} item={d.data} user={user} />
        ) : (
          <p>{d.error?.message || "Loading investigation…"}</p>
        )}
      </div>
    );
  const rows = q.data?.filter((x) => !filter || filter === x.state);
  return (
    <div className="approvals">
      <h1>Approval queue</h1>
      <p>Investigations, pending decisions and version history.</p>
      <div className="card">
        <div className="heading">
          <h3>{rows?.length ?? 0} investigations</h3>
          <select
            aria-label="Filter decisions"
            value={filter}
            onChange={(e) => select(e.target.value)}
          >
            <option value="">All decisions</option>
            {Array.from(new Set(q.data?.map((x) => x.state))).map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </div>
        {q.error ? (
          <p role="alert">{q.error.message}</p>
        ) : !rows ? (
          <p>Loading queue…</p>
        ) : !rows.length ? (
          <div className="empty">
            <ClipboardCheck />
            <h3>No investigations here</h3>
            <p>
              Open an issue in{" "}
              <Link className="text-link" to="/quality">
                Data quality
              </Link>{" "}
              or a pair in{" "}
              <Link className="text-link" to="/matching">
                Product matching
              </Link>{" "}
              to gather evidence.
            </p>
          </div>
        ) : (
          rows.map((x) => (
            <button
              className="caseRow"
              key={x.id}
              onClick={() => set({ id: x.id })}
            >
              <span>
                <b>{x.type}</b>
                <p>
                  {x.dataset} · {x.severity}
                </p>
              </span>
              <span>{new Date(x.updated_at).toLocaleString()}</span>
              <strong>{x.state}</strong>
              <ChevronRight size={16} />
            </button>
          ))
        )}
      </div>
    </div>
  );
}

function Workspace({ item, user }: { item: Case; user: Profile }) {
  const s = item.snapshot,
    r = s.report;
  const [changes, edit] = useState<Record<string, string>>({}),
    [notes, note] = useState(""),
    [confirmed, confirm] = useState(false);
  const cache = useQueryClient();
  const action = useMutation({
    mutationFn: (name: string) =>
      api<Case>(
        "approvals/" + item.id + "/" + name,
        {
          epoch: item.epoch,
          request_id: crypto.randomUUID(),
          notes,
          changes: name === "modify" ? changes : {},
          confirm_conflicts: confirmed,
        },
        user.csrf,
      ),
    onSuccess: async () => {
      await cache.invalidateQueries({
        predicate: (q) => q.queryKey[0] !== "me",
      });
    },
  });
  const writable = user.role !== "analyst";
  const review =
    writable && ["Review", "Deferred", "Second review"].includes(item.state);
  function button(key: string, label: string, disabled = false) {
    return (
      <button
        key={key}
        className={
          ["approve", "modify", "resume"].includes(key)
            ? "primary"
            : "secondary"
        }
        disabled={disabled || action.isPending}
        onClick={() => action.mutate(key)}
      >
        {action.isPending && action.variables === key ? "Saving…" : label}
      </button>
    );
  }
  const retry = ["Gather", "Refresh"].includes(item.state);
  const pair = s.records?.length === 2;
  const dirty = Object.keys(changes).length > 0;
  const editable = review && !!s.records?.[0].base;
  const needsConfirm = !!r?.conflicts.length;
  return (
    <>
      <div className="heading">
        <h1>{s.type}</h1>
        <strong>{item.state}</strong>
      </div>
      {action.error && (
        <p role="alert">
          {action.error.message}{" "}
          <button
            className="text-link"
            onClick={() =>
              cache.invalidateQueries({ queryKey: ["case", item.id] })
            }
          >
            Reload decision
          </button>
        </p>
      )}
      {retry && (
        <section className="card">
          <p>
            {item.state === "Refresh"
              ? "Decision committed. Refresh the affected scores to finish."
              : "Evidence collection paused."}
          </p>
          {writable && button("resume", "Resume investigation")}
        </section>
      )}
      {r && (
        <>
          <section className="card">
            <div className="heading">
              <h3>Evidence</h3>
              <b>{r.mode}</b>
            </div>
            <p>
              {s.severity} · {s.impact.records} records across{" "}
              {s.impact.datasets} datasets · Original uploads preserved
            </p>
            {r.observations.map((x) => (
              <p key={x}>{x}</p>
            ))}
            {s.before_score != null && (
              <p>Health before review · {s.before_score} / 100</p>
            )}
            <h4>Possible cause</h4>
            <p>{r.suspected_cause}</p>
            <h4>Recommendation</h4>
            <p>{r.recommendation}</p>
            {r.limitations.map((t) => (
              <p key={t}>{t}</p>
            ))}
            <details>
              <summary>Tool results and identifiers</summary>
              <p>Subject {s.subject}</p>
              <p>Model {s.model}</p>
              <p>Workflow {item.thread_id}</p>
              {s.records.map((x) => (
                <p key={x.id}>
                  {x.source} · {x.id} · revision {x.revision ?? "unavailable"}
                </p>
              ))}
              {Object.entries(s.facts).map(([k, v]) => (
                <div key={k}>
                  <b>{k}</b>
                  <pre>{JSON.stringify(v, null, 2)}</pre>
                </div>
              ))}
            </details>
          </section>
          <section className="card">
            <h3>
              {pair ? "Canonical product proposal" : "Correction proposal"}
            </h3>
            <p>{s.validation}</p>
            {pair && (
              <p>
                Each source keeps its SKU. Shared nonempty values will be copied
                to both records.
              </p>
            )}
            <div className={"fieldRow " + (pair ? "pairFields" : "")}>
              <b>Field</b>
              {s.records.map((x) => (
                <b key={x.id}>
                  {x.dataset} · v{x.version}
                  <p>{x.source}</p>
                </b>
              ))}
              <b>Proposed</b>
            </div>
            {Object.keys(s.proposed).map((k) => {
              const vals = s.records.map((x) => x.fields[k]);
              const conflict = r.conflicts.includes(k),
                empty = vals.some((v) => !v);
              const changed =
                s.proposed[k] !== vals[0] || changes[k] !== undefined;
              return (
                <div
                  className={"fieldRow " + (pair ? "pairFields" : "")}
                  key={k}
                >
                  <div>
                    <b>{k}</b>
                    <p
                      className={
                        conflict ? "conflict" : empty ? "missing" : "agree"
                      }
                    >
                      {conflict
                        ? "× Conflict"
                        : empty
                          ? "– Missing"
                          : changed
                            ? "↗ Changed"
                            : pair
                              ? "✓ Match"
                              : "✓ Same"}
                    </p>
                  </div>
                  {vals.map((v, i) => (
                    <span key={i}>{v || "—"}</span>
                  ))}
                  {editable ? (
                    <input
                      className={changed ? "changed" : ""}
                      aria-label={"Proposed " + k}
                      value={changes[k] ?? s.proposed[k] ?? ""}
                      onChange={(e) =>
                        edit({ ...changes, [k]: e.target.value })
                      }
                    />
                  ) : (
                    <span>{s.proposed[k] || "—"}</span>
                  )}
                </div>
              );
            })}
            {pair && (
              <div className="fieldRow pairFields">
                <b>Model codes</b>
                {s.records.map((x) => (
                  <span key={x.id}>{x.models.join(", ") || "—"}</span>
                ))}
                <span>From name</span>
              </div>
            )}
            {s.canonical && <p>Canonical ID · {s.canonical}</p>}
          </section>
          {s.metrics && (
            <section className="card">
              <h3>Outcome · {item.state}</h3>
              {s.metrics.map((m, i) => (
                <div key={i}>
                  <p>
                    {m.dataset} · Health{" "}
                    {s.before_score != null ? s.before_score + " → " : ""}
                    {m.score ?? "N/A"} · {m.issues} issues · Revision{" "}
                    {s.final?.[i].revision}
                  </p>
                  <pre>{JSON.stringify(s.final?.[i].fields, null, 2)}</pre>
                </div>
              ))}
              <Link className="text-link" to="/quality">
                View quality reports
              </Link>
            </section>
          )}
          {(review || (writable && item.state === "Approved")) && (
            <section className="card">
              <h3>Reviewer decision</h3>
              <label>
                Reviewer notes
                <textarea
                  maxLength={1500}
                  value={notes}
                  onChange={(e) => note(e.target.value)}
                />
              </label>
              {review && needsConfirm && (
                <label className="confirm">
                  <input
                    type="checkbox"
                    checked={confirmed}
                    onChange={(e) => confirm(e.target.checked)}
                  />
                  I reviewed all conflicts and accept the proposed canonical
                  fields.
                </label>
              )}
              {dirty && (
                <p>
                  Save edits before approving. Other decisions discard unsaved
                  edits.
                </p>
              )}
              <div className="decisionBar">
                {review ? (
                  <>
                    {editable && button("modify", "Save proposal", !dirty)}
                    {editable &&
                      button(
                        "approve",
                        pair ? "Approve merge" : "Approve correction",
                        dirty ||
                          (needsConfirm && !confirmed) ||
                          (!pair && !Object.keys(s.changes).length),
                      )}
                    {button("reject", "Reject")}
                    {button("request-review", "Request another review")}
                    {pair && button("distinct", "Mark distinct")}
                    {button("defer", "Defer")}
                  </>
                ) : (
                  button("reverse", "Reverse with new version")
                )}
              </div>
              {action.error && <p role="alert">{action.error.message}</p>}
            </section>
          )}
        </>
      )}
      <section className="card">
        <h3>Activity and audit history</h3>
        {item.steps.map((x, i) => (
          <details key={i}>
            <summary>
              {x.step} · {x.evidence.state} · {x.evidence.actor} ·{" "}
              {x.evidence.ms} ms
            </summary>
            <p>
              {new Date(x.created_at).toLocaleString()} · {x.evidence.notes}
            </p>
            <pre>{JSON.stringify(x.evidence, null, 2)}</pre>
          </details>
        ))}
      </section>
    </>
  );
}
