import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  ArrowLeft,
  ArrowRight,
  UploadCloud,
  FileSpreadsheet,
  Download,
  ChevronRight,
  Search,
  FileCheck2,
} from "lucide-react";
import { api, type Profile } from "./api";
import "./datasets.css";

type Source = { id: string; name: string; domain: string };
type Sample = { name: string; domain: string; origin: string; rows: number };
type Preview = {
  id: string;
  name: string;
  origin: string;
  filename: string;
  headers: string[];
  types: string[];
  fields: string[];
  required: string[];
  mapping: Record<string, string>;
  preview: string[][];
  total: number;
  checksum: string;
  duplicate: number | null;
  encoding: string;
};
type Dataset = {
  id: string;
  name: string;
  domain: string;
  origin: string;
  source: string;
  source_id: string;
  version: number;
  created_at: string;
  checksum: string;
  metadata: {
    filename: string;
    encoding: string;
    headers: string[];
    mapping: Record<string, string>;
    provenance: { url?: string; seed?: number };
  };
  state: string;
  counts: {
    total: number;
    accepted: number;
    rejected: number;
    missing: number;
    warnings: number;
    duration_ms: number;
  };
};
type RecordPage = Dataset & {
  more: boolean;
  rows: {
    line: string;
    raw: string[];
    revision: number | null;
    normalized: Record<string, string | null> | null;
    errors: string[];
    warnings: string[];
  }[];
};
const count = (n: number) => n.toLocaleString("en-US");
const date = (s: string) => new Date(s).toLocaleString();
type Draft = { source: string; name: string };
function Grid({
  headers,
  values,
  types,
}: {
  headers: string[];
  values: string[][];
  types?: string[];
}) {
  return (
    <div className="grid-scroll" tabIndex={0}>
      <table>
        <thead>
          <tr>
            {headers.map((h, i) => (
              <th key={i}>
                {h}
                {types && <span>{types[i]}</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {values.map((row, i) => (
            <tr key={i}>
              {row.map((v, j) => (
                <td key={j}>{v === "" ? "—" : v}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {!values.length && <p className="p-4">No matching rows.</p>}
    </div>
  );
}
function Wizard({
  user,
  close,
  done,
  draft,
}: {
  user: Profile;
  close: () => void;
  done: (id: string) => void;
  draft: Draft;
}) {
  const sources = useQuery({
    queryKey: ["sources", user.org_id],
    queryFn: () => api<Source[]>("sources"),
  });
  const samples = useQuery({
    queryKey: ["samples"],
    queryFn: () => api<Sample[]>("datasets/samples"),
  });
  const [source, setSource] = useState(draft.source),
    [name, setName] = useState(draft.name),
    [sample, setSample] = useState("");
  const [file, setFile] = useState<File>(),
    [preview, setPreview] = useState<Preview>(),
    [mapping, map] = useState<Record<string, string>>({});
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const domain = sources.data?.find((s) => s.id === source)?.domain;
  const missing = preview?.required.filter((k) => !mapping[k]) ?? [];
  const used = Object.values(mapping).filter(Boolean);
  const repeated = new Set(used).size !== used.length;
  async function submit() {
    const data = new FormData();
    data.set("source_id", source);
    data.set("name", name);
    if (sample) data.set("sample", sample);
    else if (file) data.set("file", file);
    else {
      setError("Choose a file or prepared sample.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      if (!preview) {
        const p = await api<Preview>("datasets/upload", data, user.csrf);
        setPreview(p);
        map(p.mapping);
      } else {
        data.set("checksum", preview.checksum);
        data.set(
          "mapping",
          JSON.stringify(
            Object.fromEntries(Object.entries(mapping).filter(([, v]) => v)),
          ),
        );
        const saved = await api<{ id: string }>(
          "datasets/" + preview.id + "/confirm-mapping",
          data,
          user.csrf,
        );
        done(saved.id);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button
        disabled={busy}
        className="back"
        onClick={() =>
          preview ? (setPreview(undefined), setError("")) : close()
        }
      >
        <ArrowLeft /> {preview ? "Change file" : "Datasets"}
      </button>
      <h1>Import dataset</h1>
      <div className="steps">
        <b>1 · Choose source</b>
        <ChevronRight />
        <b className={preview ? "" : "muted"}>2 · Map columns</b>
        <ChevronRight />
        <b className="muted">3 · Review</b>
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
        className="card"
      >
        <fieldset disabled={busy} hidden={!!preview}>
          {sources.error ? (
            <p role="alert">{sources.error.message}</p>
          ) : sources.data?.length === 0 ? (
            <p>
              <Link className="text-link" to="/sources">
                Register a data source
              </Link>{" "}
              to select the domain first.
            </p>
          ) : (
            <label>
              Data source
              <select
                required
                value={source}
                onChange={(e) => {
                  setSource(e.target.value);
                  setSample("");
                }}
              >
                <option value="">Choose a registered source</option>
                {sources.data?.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} · {s.domain}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            Dataset name
            <input
              placeholder="e.g. Product catalogue"
              required
              maxLength={100}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <p>
            Reuse the same source, name and origin to create the next version.
          </p>
          <label>
            Input
            <select value={sample} onChange={(e) => setSample(e.target.value)}>
              <option value="">Upload my own file</option>
              {samples.data
                ?.filter((s) => s.domain === domain)
                .map((s) => (
                  <option key={s.name} value={s.name}>
                    {s.origin} · {s.name} · {count(s.rows)} rows
                  </option>
                ))}
            </select>
          </label>
          {samples.error && (
            <p role="alert">
              Sample files unavailable. You can still upload your own file.
            </p>
          )}
          {!sample && (
            <label className="file-box">
              <UploadCloud size={30} />
              CSV or single-sheet Excel file
              <input
                type="file"
                accept=".csv,.xlsx"
                required={!sample && !preview}
                onChange={(e) => setFile(e.target.files?.[0])}
              />
              <span>
                CSV or XLSX · 50 MB default limit · first row contains headers
              </span>
            </label>
          )}
        </fieldset>
        {preview && (
          <>
            <h3>{preview.name}</h3>
            <p>
              {preview.origin} · {preview.filename} · {preview.encoding} ·{" "}
              {count(preview.total)} rows
            </p>
            <h4>Preview · first {preview.preview.length} rows</h4>
            <Grid
              headers={preview.headers}
              types={preview.types}
              values={preview.preview}
            />
            {preview.duplicate ? (
              <p role="alert">
                This file already exists in version {preview.duplicate}. Choose
                a changed file.
              </p>
            ) : (
              <>
                <h4>Match your columns</h4>
                <p>
                  Each column can be used once. Fields marked * are required.
                  Original values are preserved.
                </p>
                <div className="mapping">
                  {preview.fields.map((k) => (
                    <label key={k}>
                      {k.replaceAll("_", " ")}
                      {preview.required.includes(k) ? " *" : ""}
                      <select
                        value={mapping[k] || ""}
                        onChange={(e) =>
                          map({ ...mapping, [k]: e.target.value })
                        }
                      >
                        <option value="">Unmapped</option>
                        {preview.headers.map((h, i) => (
                          <option key={h} value={h}>
                            {h} · {preview.types[i]}
                          </option>
                        ))}
                      </select>
                    </label>
                  ))}
                </div>
                {missing.length > 0 && (
                  <p role="alert">Map required fields: {missing.join(", ")}</p>
                )}
                {repeated && (
                  <p role="alert">Choose a different column for each field.</p>
                )}
              </>
            )}
          </>
        )}
        {error && <p role="alert">{error}</p>}
        {busy && (
          <div role="status">
            <progress aria-label="Import progress" />
            {preview ? "Validating and saving rows…" : "Reading the file…"}
          </div>
        )}
        <div className="row mt-6">
          <button
            type="submit"
            className="primary"
            disabled={
              busy ||
              !!preview?.duplicate ||
              !!missing.length ||
              repeated ||
              !source ||
              !name.trim()
            }
          >
            {preview ? "Confirm import" : "Preview file"}
            <ArrowRight />
          </button>
          <button type="button" disabled={busy} onClick={close}>
            Cancel
          </button>
        </div>
      </form>
    </>
  );
}

function History({
  id,
  close,
  revise,
}: {
  id: string;
  close: () => void;
  revise?: (d: Draft) => void;
}) {
  const [version, setVersion] = useState<number>(),
    [filter, setFilter] = useState("all"),
    [offset, setOffset] = useState(0),
    [raw, setRaw] = useState(true);
  const path = "datasets/" + id;
  const history = useQuery({
    queryKey: ["datasets", id, "history"],
    queryFn: () => api<Dataset[]>(path + "/versions"),
  });
  const q = useQuery({
    queryKey: ["datasets", id, version, filter, offset],
    queryFn: () =>
      api<RecordPage>(
        path +
          "/preview?status=" +
          filter +
          "&offset=" +
          offset +
          (version ? "&version=" + version : ""),
      ),
  });
  const d = q.data;
  const fields = d
    ? [
        ...new Set([
          ...Object.keys(d.metadata.mapping),
          ...d.rows.flatMap((r) => Object.keys(r.normalized || {})),
        ]),
      ]
    : [];
  const headers = d?.metadata.headers || [];
  const extra = d?.rows.some((r) => r.raw.length > headers.length);
  return (
    <>
      <button className="back" onClick={close}>
        <ArrowLeft />
        Datasets
      </button>
      {(q.error || history.error) && (
        <p role="alert">{(q.error || history.error)?.message}</p>
      )}
      {q.isPending && <p role="status">Loading records…</p>}
      {d && (
        <>
          <div className="heading">
            <h1>{d.name}</h1>
            <Link
              className="text-link"
              to={"/quality?dataset=" + d.id + "&version=" + d.version}
            >
              View data quality
            </Link>
            {revise && (
              <button
                className="primary"
                onClick={() => revise({ name: d.name, source: d.source_id })}
              >
                New version
              </button>
            )}
          </div>
          <p>
            {d.source} · {d.domain} · {d.origin} · {d.state}
          </p>
          <label>
            Version history
            <select
              value={d.version}
              onChange={(e) => {
                setVersion(Number(e.target.value));
                setOffset(0);
                setFilter("all");
              }}
            >
              {history.data?.map((v) => (
                <option key={v.version} value={v.version}>
                  Version {v.version} · {date(v.created_at)} ·{" "}
                  {count(v.counts.total)} rows
                </option>
              ))}
            </select>
          </label>
          <div className="totals">
            {Object.entries({
              Rows: d.counts.total,
              Accepted: d.counts.accepted,
              Rejected: d.counts.rejected,
              "Missing cells": d.counts.missing,
              Warnings: d.counts.warnings,
            }).map(([k, v]) => (
              <div key={k}>
                {k}
                <strong>{count(v)}</strong>
              </div>
            ))}
          </div>
          <details>
            <summary>Import details · {d.counts.duration_ms} ms</summary>
            <p>
              {d.metadata.filename} · {d.metadata.encoding}
            </p>
            <p>SHA-256 · {d.checksum}</p>
            <p>
              {d.metadata.provenance.url}
              {d.origin === "Synthetic" && "Seed " + d.metadata.provenance.seed}
            </p>
            <p>
              {Object.entries(d.metadata.mapping)
                .map(([field, col]) => col + " → " + field)
                .join(" · ")}
            </p>
          </details>
          <div className="card">
            <div className="heading">
              <h3>Records</h3>
              <div className="downloads">
                {["accepted", "rejected"].map((s) => (
                  <a
                    key={s}
                    href={
                      "/api/v1/" +
                      path +
                      "/export?status=" +
                      s +
                      "&version=" +
                      d.version
                    }
                  >
                    <Download />
                    {s} CSV
                  </a>
                ))}
              </div>
            </div>
            <div className="controls">
              <select
                aria-label="Filter rows"
                value={filter}
                onChange={(e) => {
                  setFilter(e.target.value);
                  setOffset(0);
                }}
              >
                {["all", "accepted", "rejected", "warnings"].map((x) => (
                  <option key={x} value={x}>
                    {x === "all" ? "All rows" : x}
                  </option>
                ))}
              </select>
              <select
                value={raw ? "original" : "normalized"}
                aria-label="View values"
                onChange={(e) => setRaw(e.target.value === "original")}
              >
                <option value="original">Original values</option>
                <option value="normalized">Normalized values</option>
              </select>
            </div>
            <Grid
              headers={[
                "Record",
                "Result",
                ...(raw
                  ? [...headers, ...(extra ? ["Extra cells"] : [])]
                  : fields),
              ]}
              values={d.rows.map((r) => [
                !raw && r.revision && r.revision > 1
                  ? r.line + " · revision " + r.revision
                  : r.line,
                [...r.errors, ...r.warnings].join(" · ") || "Accepted",
                ...(raw
                  ? [
                      ...headers.map((_, i) => r.raw[i] ?? ""),
                      ...(extra
                        ? [r.raw.slice(headers.length).join(", ")]
                        : []),
                    ]
                  : fields.map((k) => r.normalized?.[k] ?? "")),
              ])}
            />
            <div className="heading mt-4">
              <button disabled={!offset} onClick={() => setOffset(offset - 20)}>
                Previous
              </button>
              <span>Page {offset / 20 + 1}</span>
              <button disabled={!d.more} onClick={() => setOffset(offset + 20)}>
                Next
              </button>
            </div>
          </div>
        </>
      )}
    </>
  );
}
export function Datasets({ user }: { user: Profile }) {
  const cache = useQueryClient();
  const params = new URLSearchParams(location.search);
  const [id, select] = useState(params.get("dataset") || ""),
    [draft, edit] = useState<Draft | undefined>(
      params.has("upload") ? { source: "", name: "" } : undefined,
    ),
    [search, setSearch] = useState("");
  const writable = user.role !== "analyst";
  const list = useQuery({
    queryKey: ["datasets", user.org_id],
    queryFn: async () => {
      const all: Dataset[] = [];
      for (;;) {
        const page = await api<Dataset[]>("datasets?offset=" + all.length);
        all.push(...page);
        if (page.length < 100) return all;
      }
    },
    enabled: !draft && !id,
  });
  const rows = list.data?.filter((d) =>
    [d.name, d.source, d.domain, d.origin]
      .join(" ")
      .toLowerCase()
      .includes(search.toLowerCase()),
  );
  return (
    <div className="datasets">
      {draft && writable ? (
        <Wizard
          draft={draft}
          user={user}
          close={() => edit(undefined)}
          done={(value) => {
            cache.removeQueries({ queryKey: ["datasets"] });
            edit(undefined);
            select(value);
          }}
        />
      ) : id ? (
        <History
          id={id}
          close={() => select("")}
          revise={writable ? edit : undefined}
        />
      ) : (
        <>
          <div className="heading">
            <h1>Datasets</h1>
            {writable && (
              <button
                className="primary"
                onClick={() => edit({ source: "", name: "" })}
              >
                <UploadCloud />
                Import dataset
              </button>
            )}
          </div>
          <p>
            Inspect original records, review rejected rows and compare import
            history.
          </p>
          <section className="card">
            <div className="finder">
              <Search />
              <input
                type="search"
                aria-label="Search datasets"
                placeholder="Search name, source, domain or origin"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            {list.error ? (
              <p role="alert">{list.error.message}</p>
            ) : !rows ? (
              <p>Loading datasets…</p>
            ) : !rows.length ? (
              <div className="empty">
                <FileSpreadsheet size={40} />
                <h3>{search ? "No matching datasets" : "No datasets yet"}</h3>
                <p>
                  {writable
                    ? "Choose a registered source to preview your first file."
                    : "Your team’s imports will appear here."}
                </p>
              </div>
            ) : (
              rows.map((d) => (
                <button
                  className="dataset-item"
                  key={d.id}
                  onClick={() => select(d.id)}
                >
                  <FileCheck2 />
                  <div>
                    <strong>
                      {d.name} · v{d.version}
                    </strong>
                    <p>
                      {d.source} · {d.domain} · {d.origin}
                    </p>
                    <p>{date(d.created_at)}</p>
                  </div>
                  <div>
                    <strong>{count(d.counts.total)} rows</strong>
                    <p className={d.state === "Imported" ? "good" : "review"}>
                      {d.state}
                    </p>
                  </div>
                  <ChevronRight />
                </button>
              ))
            )}
          </section>
        </>
      )}
    </div>
  );
}
