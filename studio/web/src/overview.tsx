import type { ReactNode } from "react";
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Check,
  CircleAlert,
  Database,
  FileSearch,
  FlaskConical,
  Gauge,
  ListChecks,
  ScanLine,
  Terminal,
} from "lucide-react";
import { Link } from "react-router-dom";
import { pct, patternNames, useSummary } from "./data";
import type { Sample, Summary } from "./data";
import { Brand, Flow, Heading, Metric, Pill, State } from "./ui";

function comparisons(data: Summary) {
  const dev = data.samples[0];
  return {
    base: dev.experiments[0],
    best: dev.experiments.at(-1)!,
    hold: data.samples.find((s) => s.id === "holdout")!,
  };
}
const colors = ["indigo", "mint", "amber"];
function DatasetBars({ samples }: { samples: Sample[] }) {
  return (
    <div className="bars">
      {samples.map((sample) => {
        const arm = sample.experiments.at(-1)!;
        return (
          <div className="bar-case" key={sample.id}>
            <div>
              <strong>{sample.name}</strong>
              <small>{arm.descriptions} jobs</small>
              <b>{pct(arm.recall)}</b>
            </div>
            <div
              className="track"
              role="img"
              aria-label={sample.name + " recall " + pct(arm.recall)}
            >
              <span
                className={sample.id === "holdout" ? "amber" : ""}
                style={{ width: pct(arm.recall) }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}
export function Overview() {
  const query = useSummary();
  const data = query.data;
  if (!data)
    return (
      <State
        loading={query.isPending}
        error={query.error}
        retry={query.refetch}
      />
    );
  const { base, best, hold } = comparisons(data);
  const holdResult = hold.experiments.at(-1)!;
  const errors = Object.values(data.errors).reduce((a, b) => a + b, 0);
  return (
    <>
      <Heading
        title="Reliability overview"
        detail="Measure extraction quality, investigate errors, and track what needs human review."
        actions={
          <Link className="btn primary" to="/studio/extract">
            <Terminal size={17} /> Run extraction
          </Link>
        }
      />
      <section className="overview-banner">
        <div className="banner-content">
          <div className="eyebrow">
            <i /> GENERALIZATION CHECK
          </div>
          <h2>
            Recall drops on
            <br /> unseen descriptions
          </h2>
          <p>
            The extractor recovered {best.tp} of {best.tp + best.fn} required
            skills on development. On the synthetic holdout it recovered{" "}
            {holdResult.tp} of {holdResult.tp + holdResult.fn}.
          </p>
        </div>
        <div className="banner-stats">
          <div>
            <span>DEVELOPMENT RECALL</span>
            <strong>{pct(best.recall)}</strong>
            <small>Official sample · {best.descriptions} jobs</small>
          </div>
          <div>
            <span>SYNTHETIC HOLDOUT RECALL</span>
            <strong>{pct(holdResult.recall)}</strong>
            <small>Unseen wording · {holdResult.descriptions} jobs</small>
          </div>
        </div>
      </section>
      <section className="metric-section">
        <div className="section-head">
          <h2>Official development results</h2>
          <Pill>Original baseline → optimized</Pill>
        </div>
        <div className="metrics-grid">
          <Metric
            name="Precision"
            value={pct(best.precision)}
            detail={
              <>
                <ArrowUpRight size={13} />
                {pct(base.precision)} baseline
              </>
            }
          />
          <Metric
            name="Recall"
            value={pct(best.recall)}
            detail={
              <>
                <ArrowUpRight size={13} />
                {pct(base.recall)} baseline
              </>
            }
          />
          <Metric
            name="F1 score"
            value={pct(best.f1)}
            detail={
              <>
                <ArrowUpRight size={13} />
                {pct(base.f1)} baseline
              </>
            }
          />
          <Metric
            name="Exact match"
            value={pct(best.exact_match_rate)}
            detail={
              <>
                <ArrowUpRight size={13} />
                {pct(base.exact_match_rate)} baseline
              </>
            }
          />
          <Metric
            name="Missed skills"
            value={pct(best.missed_skill_rate)}
            detail={
              <>
                <ArrowDownRight size={13} />
                {pct(base.missed_skill_rate)} baseline
              </>
            }
          />
          <Metric
            name="Invalid tags"
            value={best.unmapped}
            detail={
              <>
                <Check size={13} />
                {base.unmapped} baseline
              </>
            }
          />
        </div>
      </section>
      <div className="grid-two">
        <section className="surface pad">
          <div className="section-head">
            <div>
              <h2>Recall across datasets</h2>
              <p>Required skills · combined extractor</p>
            </div>
            <FlaskConical size={19} />
          </div>
          <DatasetBars samples={data.samples} />
          <Link to="/studio/experiments" className="text-link">
            Compare experiments <ArrowRight size={15} />
          </Link>
        </section>
        <section className="surface pad">
          <div className="section-head">
            <div>
              <h2>Error resolution</h2>
              <p>
                {best.resolved} of {errors} original errors resolved on
                development
              </p>
            </div>
            <ScanLine size={19} />
          </div>
          <div className="error-track" aria-hidden="true">
            {Object.entries(data.errors).map(([name, count], i) => (
              <span key={name} className={colors[i]} style={{ flex: count }} />
            ))}
          </div>
          <div className="legend">
            {Object.entries(data.errors).map(([name, count], i) => (
              <div key={name}>
                <i className={colors[i]} />
                <span>{patternNames[name]}</span>
                <b>{count}</b>
              </div>
            ))}
          </div>
          <Link to="/studio/errors" className="text-link">
            Investigate errors <ArrowRight size={15} />
          </Link>
        </section>
      </div>
      <div className="grid-two bottom">
        <section className="surface pad">
          <div className="section-head">
            <h2>Human verification</h2>
            <ListChecks size={19} />
          </div>
          <div className="review-stat">
            <strong>
              {data.reference_reviewed}
              <span> / {base.descriptions}</span>
            </strong>
            <Pill tone="warn">Provisional reference</Pill>
          </div>
          <p className="muted">
            Independent verification in the frozen benchmark.{" "}
            {data.local_completed > 0 &&
              "Local adjudications are tracked in the review queue."}
          </p>
          <Link className="text-link" to="/studio/review">
            Open review queue <ArrowRight size={15} />
          </Link>
        </section>
        <section className="surface pad">
          <div className="section-head">
            <h2>Reliability risks</h2>
            <CircleAlert size={19} />
          </div>
          <p>
            All {holdResult.fn} missed holdout skills escaped the uncertainty
            checks. Development scores reflect templates used to refine the
            extractor.
          </p>
          <p className="muted">
            Normalize approved aliases before taxonomy filtering. The
            canonical-only arm lost valid predictions.
          </p>
          <Link className="text-link" to="/studio/docs?section=findings">
            Read validation notes <ArrowRight size={15} />
          </Link>
        </section>
      </div>
    </>
  );
}
export function Landing({ theme }: { theme: ReactNode }) {
  const query = useSummary();
  const data = query.data;
  const values = data ? comparisons(data) : null;
  return (
    <div className="landing">
      <header className="landing-nav wrap">
        <Brand />
        <nav aria-label="Product navigation">
          <a href="#method">Method</a>
          <Link to="/studio/docs">Documentation</Link>
        </nav>
        <div>
          {theme}
          <Link to="/studio" className="btn">
            Launch Studio <ArrowUpRight size={16} />
          </Link>
        </div>
      </header>
      <main>
        <section className="hero wrap">
          <div className="hero-copy">
            <div className="eyebrow">
              <i /> SKILL EXTRACTION EVALUATION
            </div>
            <h1>
              Reliable skill intelligence.
              <br />
              <em>Built on evidence.</em>
            </h1>
            <p>
              Evaluate skill tags, trace each decision to a job description, and
              see where extraction still needs human judgment.
            </p>
            <div className="hero-actions">
              <Link to="/studio" className="btn primary">
                Launch Studio <ArrowRight size={18} />
              </Link>
              <Link to="/studio/experiments" className="btn">
                Explore evaluation <ArrowUpRight size={16} />
              </Link>
            </div>
          </div>
          <div className="preview">
            <div className="preview-top">
              <img src="/studio-mark.svg" width="24" height="24" alt="" /> Skill
              Reliability Studio <span>Evaluation preview</span>
            </div>
            {data && values ? (
              <div className="preview-body">
                <div className="preview-heading">
                  <span>RELIABILITY OVERVIEW</span>
                  <h2>From baseline to evidence</h2>
                </div>
                <div className="preview-metrics">
                  <div>
                    <small>Baseline F1</small>
                    <b>{pct(values.base.f1)}</b>
                  </div>
                  <div>
                    <small>Development F1</small>
                    <b>{pct(values.best.f1)}</b>
                  </div>
                  <div>
                    <small>Holdout F1</small>
                    <b>{pct(values.hold.experiments.at(-1)!.f1)}</b>
                  </div>
                </div>
                <div className="preview-chart">
                  <h3>Required-skill recall</h3>
                  <DatasetBars
                    samples={data.samples.filter(
                      (s) => s.id === "development" || s.id === "holdout",
                    )}
                  />
                </div>
              </div>
            ) : (
              <State
                loading={query.isPending}
                error={query.error}
                retry={query.refetch}
              />
            )}
            <div className="preview-bottom">
              <span>
                <i /> Recorded evaluation
              </span>
              <Link to="/studio">
                Open overview <ArrowUpRight size={14} />
              </Link>
            </div>
          </div>
        </section>
        <section className="proof wrap" aria-label="Evaluation evidence">
          <Metric
            name="Official descriptions"
            value={values?.base.descriptions ?? "—"}
            detail="Frozen evaluation"
          />
          <Metric
            name="Errors investigated"
            value={values ? values.base.fp + values.base.fn : "—"}
            detail="Source evidence for each error"
          />
          <Metric
            name="Errors resolved"
            value={values?.best.resolved ?? "—"}
            detail="Official development replay"
          />
          <Metric
            name="Invalid accepted tags"
            value={values?.best.unmapped ?? "—"}
            detail="Combined development extractor"
          />
        </section>
        <section className="wrap landing-section">
          <div className="landing-section-title">
            <h2>Follow a tag from source to score</h2>
            <p>Explore the workflows behind the recorded evaluation.</p>
          </div>
          <div className="capabilities">
            {[
              [
                Terminal,
                "Extraction playground",
                "Run the Python extractor on a description and inspect which words support each skill.",
                "/studio/extract",
              ],
              [
                Database,
                "Taxonomy and datasets",
                "Compare raw predictions, canonical skills, and evidence across evaluated jobs.",
                "/studio/datasets",
              ],
              [
                FileSearch,
                "Error analysis",
                "Trace unsupported tags and missed requirements to specific examples.",
                "/studio/errors",
              ],
              [
                FlaskConical,
                "Experiment comparison",
                "Compare filtering, alias normalization, evidence checks, and recall passes.",
                "/studio/experiments",
              ],
              [
                ListChecks,
                "Human review",
                "Save a blind annotation before revealing the reference for adjudication.",
                "/studio/review",
              ],
              [
                Gauge,
                "Performance and cost",
                "Inspect recorded benchmarks and measured extraction requests.",
                "/studio/performance",
              ],
            ].map(([Icon, title, body, path]) => {
              const Glyph = Icon as typeof Terminal;
              return (
                <Link key={String(path)} to={String(path)}>
                  <Glyph size={21} />
                  <div>
                    <h3>{String(title)}</h3>
                    <p>{String(body)}</p>
                  </div>
                  <ArrowUpRight size={17} />
                </Link>
              );
            })}
          </div>
        </section>
        <section className="wrap landing-section" id="method">
          <div className="landing-section-title">
            <h2>How the evaluation works</h2>
            <p>
              The offline scorer compares frozen references with supplied or
              extracted tags.
            </p>
          </div>
          <Flow />
        </section>
        {values && (
          <section className="wrap transparency">
            <div>
              <CircleAlert size={20} />
              <h2>Where the evidence stops</h2>
            </div>
            <p>
              Development recall reached {pct(values.best.recall)}. The first
              pass on the synthetic holdout reached{" "}
              {pct(values.hold.experiments.at(-1)!.recall)}. The official frozen
              reference has {data?.reference_reviewed} independently verified
              jobs. Production reliability still needs representative
              human-reviewed data.
            </p>
            <Link className="text-link" to="/studio/docs?section=findings">
              Read the limitations <ArrowRight size={16} />
            </Link>
          </section>
        )}
      </main>
      <footer className="wrap landing-footer">
        <Brand />
        <Link to="/studio/docs">Documentation</Link>
        <Link to="/studio">Studio</Link>
      </footer>
    </div>
  );
}
