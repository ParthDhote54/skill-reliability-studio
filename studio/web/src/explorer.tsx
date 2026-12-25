import { useDeferredValue, useState } from "react";
import { Download, Search } from "lucide-react";
import { apiHref, stageNames, useApi, useSummary } from "./data";
import type { Job } from "./data";
import { Dialog, Evidence, Heading, Pill, State, Tags } from "./ui";

export default function Explorer() {
  const config = useSummary();
  const [dataset, setDataset] = useState("");
  const sample =
    dataset || config.data?.samples.find((s) => s.records)?.id || "";
  const [query, setQuery] = useState("");
  const search = useDeferredValue(query);
  const [correctness, setCorrectness] = useState("");
  const [stage, setStage] = useState("");
  const [skill, setSkill] = useState("");
  const [error, setError] = useState("");
  const [index, setIndex] = useState(0);
  const [selected, setSelected] = useState<Job | null>(null);
  const [quote, setQuote] = useState<string | null>(null);
  const params = new URLSearchParams({
    sample,
    q: search,
    correctness,
    review: stage,
    skill,
    error,
  });
  const records = useApi<Job[]>("/records?" + params, !!sample);
  const taxonomy = useApi<string[]>("/taxonomy");
  const total = records.data?.length ?? 0;
  const page = Math.min(index, Math.max(0, Math.ceil(total / 12) - 1));
  return (
    <>
      <Heading
        title="Dataset explorer"
        detail="Compare original predictions with the extractor and inspect the source evidence."
        actions={
          sample && (
            <a className="btn" href={apiHref("/records.csv?" + params)}>
              <Download size={16} /> Export CSV
            </a>
          )
        }
      />
      <div className="surface">
        <div className="filter-bar">
          <label className="query-input">
            <Search size={17} />
            <input
              aria-label="Search jobs"
              placeholder="Search jobs or skills"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setIndex(0);
              }}
            />
          </label>
          <label>
            Dataset
            <select
              value={sample}
              onChange={(e) => {
                setDataset(e.target.value);
                setStage("");
                setIndex(0);
              }}
            >
              {config.data?.samples
                .filter((s) => s.records)
                .map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
            </select>
          </label>
          <label>
            Error type
            <select
              value={error}
              onChange={(e) => {
                setError(e.target.value);
                setIndex(0);
              }}
            >
              <option value="">All errors</option>
              <option value="fp">False positives</option>
              <option value="fn">False negatives</option>
            </select>
          </label>
          <label>
            Match
            <select
              value={correctness}
              onChange={(e) => {
                setCorrectness(e.target.value);
                setIndex(0);
              }}
            >
              <option value="">All matches</option>
              <option value="exact">Exact match</option>
              <option value="miss">Has discrepancies</option>
            </select>
          </label>
          <label>
            Review status
            <select
              value={stage}
              onChange={(e) => {
                setStage(e.target.value);
                setIndex(0);
              }}
            >
              <option value="">Any status</option>
              {(sample === "development"
                ? ["pending", "annotated", "flagged", "completed"]
                : ["synthetic"]
              ).map((s) => (
                <option key={s} value={s}>
                  {stageNames[s]}
                </option>
              ))}
            </select>
          </label>
          <label>
            Skill
            <select
              value={skill}
              onChange={(e) => {
                setSkill(e.target.value);
                setIndex(0);
              }}
            >
              <option value="">All skills</option>
              {taxonomy.data?.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
        </div>
        {records.data?.length ? (
          <>
            <div
              className="table-scroll"
              tabIndex={0}
              role="region"
              aria-label="Dataset table"
            >
              <table>
                <thead>
                  <tr>
                    <th>Job</th>
                    <th>Required skills</th>
                    <th>Original predictions</th>
                    <th>Optimized</th>
                    <th>FP / FN</th>
                    <th>Exact</th>
                    <th>Review</th>
                  </tr>
                </thead>
                <tbody>
                  {records.data.slice(page * 12, page * 12 + 12).map((row) => (
                    <tr key={row.id}>
                      <td>
                        <button
                          className="text-link"
                          onClick={() => {
                            setSelected(row);
                            setQuote(row.evidence[0]?.evidence ?? null);
                          }}
                        >
                          {row.id}
                        </button>
                        <small>{row.title}</small>
                      </td>
                      <td>
                        <Tags values={row.required} />
                      </td>
                      <td>{row.original || "None"}</td>
                      <td>
                        <Tags values={row.optimized.map((s) => s.skill)} />
                      </td>
                      <td className="mono">
                        {row.fp.length} / {row.fn.length}
                      </td>
                      <td>
                        <Pill tone={row.exact ? "good" : "warn"}>
                          {row.exact ? "Exact" : "Mismatch"}
                        </Pill>
                      </td>
                      <td>{stageNames[row.stage ?? "synthetic"]}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="pagination">
              <small>
                {page * 12 + 1}–{Math.min(total, page * 12 + 12)} of {total}{" "}
                jobs
              </small>
              <button
                className="btn"
                disabled={!page}
                onClick={() => setIndex(page - 1)}
              >
                Previous
              </button>
              <button
                className="btn"
                disabled={(page + 1) * 12 >= total}
                onClick={() => setIndex(page + 1)}
              >
                Next
              </button>
            </div>
          </>
        ) : (
          <State
            loading={config.isPending || records.isFetching}
            error={records.error ?? config.error}
            retry={
              records.error
                ? records.refetch
                : config.error
                  ? config.refetch
                  : undefined
            }
            empty="No jobs match these filters."
          />
        )}
      </div>
      {selected && (
        <Dialog
          drawer
          title={selected.id + " · " + selected.title}
          close={() => setSelected(null)}
        >
          <div className="drawer-content">
            <h3>Original description</h3>
            <Evidence text={selected.description} quote={quote} />
            <div className="grid-two">
              <div>
                <h3>Original predictions</h3>
                <Tags
                  values={
                    selected.original
                      ? selected.original.split(";").map((t) => t.trim())
                      : []
                  }
                />
              </div>
              <div>
                <h3>Optimized predictions</h3>
                <Tags
                  values={selected.optimized.map((s) => s.skill)}
                  tone="good"
                />
              </div>
            </div>
            <h3>Evidence</h3>
            <div className="tags">
              {selected.evidence.map((s) => (
                <button
                  className="btn"
                  key={s.skill}
                  aria-pressed={quote === s.evidence}
                  onClick={() => setQuote(s.evidence)}
                >
                  {s.skill}
                </button>
              ))}
            </div>
            <h3>False positives</h3>
            <Tags values={selected.fp} tone="alert" />
            <h3>False negatives</h3>
            <Tags values={selected.fn} tone="warn" />
            {selected.notes.map((note) => (
              <p className="muted" key={note}>
                {note}
              </p>
            ))}
          </div>
        </Dialog>
      )}
    </>
  );
}
