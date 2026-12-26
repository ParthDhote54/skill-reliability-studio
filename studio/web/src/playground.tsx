import { useEffect, useRef, useState } from "react";
import { Download, Play, RotateCcw, ScanLine, Timer, X } from "lucide-react";
import { api, captureRun, hostedApi, useSummary } from "./data";
import type { Extraction, LiveSkill } from "./data";
import { Evidence, Heading, Pill, State } from "./ui";

const examples = [
  {
    name: "Data analyst",
    text: "Our company uses Kubernetes. Required: SQL, Python and Microsoft Excel. Tableau is nice to have. Java is not required.",
    tags: "Excel; Kubernetes; Power BI; Analytics",
  },
  {
    name: "Frontend engineer",
    text: "Requirements:\n- TypeScript and React\n- HTML/CSS\nOptional:\n- Figma\nOur team uses Jira.",
    tags: "TS; React; Jira; Design",
  },
  {
    name: "Alternative skills",
    text: "You must know Python or Java. Required: Git and REST APIs. Experience with Docker is preferred.",
    tags: "Git; Python; API",
  },
  {
    name: "Implicit requirement",
    text: "Your duties include drafting blog posts and landing pages. Familiarity with WordPress is preferred.",
    tags: "Content Writing; WP; Copy Editing",
  },
];
export default function Playground() {
  const [sample, setSample] = useState("0");
  const [description, setDescription] = useState(examples[0].text);
  const [tags, setTags] = useState(examples[0].tags);
  const [snapshot, setSnapshot] = useState("");
  const [mode, setMode] = useState("deterministic");
  const [result, setResult] = useState<Extraction | null>(null);
  const [focused, setFocused] = useState<LiveSkill | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);
  const ref = useRef<AbortController | null>(null);
  const source = useRef<HTMLDivElement>(null);
  const modes = useSummary().data?.modes ?? ["deterministic"];
  useEffect(() => () => ref.current?.abort(), []);
  useEffect(() => {
    if (focused && window.matchMedia("(max-width:900px)").matches)
      source.current?.scrollIntoView({ block: "nearest" });
  }, [focused]);
  function load(index: string) {
    setSample(index);
    setDescription(index ? examples[Number(index)].text : "");
    setTags(index ? examples[Number(index)].tags : "");
    setResult(null);
    setFocused(null);
    setError(null);
  }
  async function run() {
    const controller = new AbortController();
    ref.current = controller;
    setBusy(true);
    setError(null);
    setResult(null);
    setFocused(null);
    try {
      if (hostedApi) await api("/health", { signal: controller.signal });
      const data = await api<Extraction>("/extract", {
        method: "POST",
        signal: controller.signal,
        body: JSON.stringify({ description, mode, predictions: tags }),
      });
      if (ref.current !== controller || controller.signal.aborted) return;
      setSnapshot(description);
      setResult(data);
      captureRun(data);
    } catch (cause) {
      if (ref.current === controller && !controller.signal.aborted)
        setError(
          cause instanceof Error ? cause : new Error("Extraction failed."),
        );
    } finally {
      if (ref.current === controller) {
        ref.current = null;
        setBusy(false);
      }
    }
  }
  function cancel() {
    const pending = ref.current;
    ref.current = null;
    pending?.abort();
    setBusy(false);
  }
  const groups = result
    ? ([
        [
          "Required skills",
          result.skills.filter((s) => s.modality === "required"),
        ],
        [
          "Optional skills",
          result.skills.filter(
            (s) => s.modality === "optional" && !s.alternative_group,
          ),
        ],
        [
          "Alternative requirements",
          result.skills.filter((s) => s.alternative_group),
        ],
      ] as const)
    : [];
  return (
    <>
      <Heading
        title="Extraction playground"
        detail="Run the live extractor and trace each skill to its source."
      />
      <div className="work-grid">
        <section className="surface pad">
          <div className="section-head">
            <h2>Job description</h2>
            <div className="row">
              <button
                className="icon-btn"
                aria-label="Reset example"
                disabled={busy}
                onClick={() => load(sample || "0")}
              >
                <RotateCcw size={16} />
              </button>
              <button
                className="icon-btn"
                aria-label="Clear inputs"
                disabled={busy}
                onClick={() => load("")}
              >
                <X size={17} />
              </button>
            </div>
          </div>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void run();
            }}
          >
            <div className="field-pair">
              <label>
                Example
                <select
                  value={sample}
                  onChange={(e) => load(e.target.value)}
                  disabled={busy}
                >
                  <option value="">Custom description</option>
                  {examples.map((x, i) => (
                    <option key={x.name} value={i}>
                      {x.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Extraction mode
                <select
                  value={mode}
                  disabled={busy}
                  onChange={(e) => setMode(e.target.value)}
                >
                  {modes.map((item) => (
                    <option value={item} key={item}>
                      {item === "hybrid"
                        ? "Provider-assisted"
                        : "Deterministic"}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label>
              Source text
              <textarea
                rows={12}
                maxLength={12000}
                value={description}
                disabled={busy}
                onChange={(e) => {
                  setDescription(e.target.value);
                  setFocused(null);
                }}
              />
            </label>
            <div className="counter">
              {description.length.toLocaleString()} / 12,000
            </div>
            <label>
              Optional tags to audit
              <input
                value={tags}
                maxLength={2000}
                disabled={busy}
                onChange={(e) => setTags(e.target.value)}
                placeholder="SQL; Python; Excel"
              />
            </label>
            <div className="row spread form-actions">
              <small>Separate tags with semicolons.</small>
              {busy ? (
                <button
                  key="cancel"
                  className="btn"
                  type="button"
                  onClick={(event) => {
                    event.preventDefault();
                    cancel();
                  }}
                >
                  Cancel
                </button>
              ) : (
                <button
                  key="run"
                  type="submit"
                  className="btn primary"
                  disabled={!description.trim()}
                >
                  <Play size={15} /> Run extraction
                </button>
              )}
            </div>
          </form>
          {focused && (
            <div ref={source} className="quote-preview" aria-live="polite">
              <h3>Source evidence</h3>
              <Evidence text={snapshot} quote={focused.evidence} />
            </div>
          )}
        </section>
        <section className="surface pad">
          <div className="section-head">
            <h2>Extraction output</h2>
            {result && (
              <div className="row">
                <Pill>
                  <Timer size={14} />
                  {result.elapsed_ms} ms
                </Pill>
                <a
                  className="btn"
                  href={
                    "data:application/json;charset=utf-8," +
                    encodeURIComponent(JSON.stringify(result, null, 2))
                  }
                  download="studio-extraction.json"
                >
                  <Download size={14} /> Export JSON
                </a>
              </div>
            )}
          </div>
          {busy ? (
            <State
              loading
              loadingText={
                hostedApi ? "Connecting to the live extractor…" : undefined
              }
            />
          ) : error ? (
            <State error={error} retry={run} />
          ) : !result ? (
            <div className="empty-feature">
              <ScanLine size={28} />
              <h3>Evidence appears here</h3>
              <p>
                Run extraction to see the required, optional, and uncertain
                skills.
              </p>
            </div>
          ) : (
            <>
              <p className="muted usage">
                Live {result.mode} · {result.calls} model calls ·{" "}
                {result.tokens ?? "Unavailable"} tokens
                {description !== snapshot ? " · Previous input" : ""}
              </p>
              {groups.map(([title, skills]) => (
                <div key={title} className="result-group">
                  <h3>
                    {title} <small>{skills.length}</small>
                  </h3>
                  {skills.length ? (
                    skills.map((item) => (
                      <button
                        type="button"
                        key={item.skill}
                        className={
                          "skill-row " +
                          (focused?.skill === item.skill ? "chosen" : "")
                        }
                        onClick={() => setFocused(item)}
                      >
                        <strong>
                          {item.skill}
                          {item.alternative_group && (
                            <small> · {item.alternative_group}</small>
                          )}
                        </strong>
                        <span className="mono">
                          {item.phrase ?? "Inferred wording"} · {item.source}
                        </span>
                        <small>
                          {item.validation}
                          {item.span
                            ? " · " + item.span.start + "–" + item.span.end
                            : ""}
                        </small>
                      </button>
                    ))
                  ) : (
                    <p className="muted">None found</p>
                  )}
                </div>
              ))}
              {[
                ["Human review", result.review],
                [
                  "Unknown tags",
                  result.rejected.filter(
                    (r) => r.reason === "outside taxonomy",
                  ),
                ],
                [
                  "Other exclusions",
                  result.rejected.filter(
                    (r) => r.reason !== "outside taxonomy",
                  ),
                ],
              ].map(([title, list]) => (
                <div className="result-group" key={String(title)}>
                  <h3>{String(title)}</h3>
                  {(list as Extraction["review"]).length ? (
                    (list as Extraction["review"]).map((item, index) => (
                      <div className="finding" key={item.term + index}>
                        <strong>{item.term}</strong>
                        <span>{item.reason}</span>
                        {item.evidence && <small>{item.evidence}</small>}
                      </div>
                    ))
                  ) : (
                    <p className="muted">None</p>
                  )}
                </div>
              ))}
            </>
          )}
        </section>
      </div>
    </>
  );
}
