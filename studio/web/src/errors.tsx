import { useState } from "react";
import { ArrowRight } from "lucide-react";
import { patternNames, useApi, useSummary } from "./data";
import type { Audit, Job } from "./data";
import { Dialog, Evidence, Heading, Metric, Pill, State, Tags } from "./ui";
export default function Errors() {
  const [view, setView] = useState("all");
  const [pattern, setPattern] = useState("");
  const [selected, setSelected] = useState<Audit | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const summary = useSummary();
  const query = useApi<{ original: Audit[]; holdout: Job[] }>("/errors");
  const effective = summary.data?.public ? "holdout" : view;
  const items = query.data?.original.filter(
    (e) =>
      (!pattern || e.pattern === pattern) &&
      (effective === "all" || effective === e.combined_outcome),
  );
  return (
    <>
      <Heading
        title="Error analysis"
        detail="Investigate source evidence, proposed corrections, and remaining failures."
      />
      <div className="metrics-grid three">
        {Object.entries(summary.data?.errors ?? {}).map(([name, value]) => (
          <Metric
            key={name}
            name={patternNames[name]}
            value={value}
            detail="Original · official development"
          />
        ))}
      </div>
      <div className="surface error-table">
        <div className="filter-bar">
          <div className="segments" aria-label="Error view">
            {(summary.data?.public
              ? [["holdout", "Synthetic holdout"]]
              : [
                  ["all", "All original"],
                  ["resolved", "Resolved"],
                  ["remaining", "Unresolved"],
                  ["holdout", "Synthetic holdout"],
                ]
            ).map(([key, title]) => (
              <button
                key={key}
                aria-pressed={effective === key}
                onClick={() => setView(key)}
              >
                {title}
              </button>
            ))}
          </div>
          {effective !== "holdout" && (
            <label>
              Category
              <select
                value={pattern}
                onChange={(e) => setPattern(e.target.value)}
              >
                <option value="">All categories</option>
                {Object.entries(patternNames).map(([key, value]) => (
                  <option key={key} value={key}>
                    {value}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        {query.isPending || query.error ? (
          <State
            loading={query.isPending}
            error={query.error}
            retry={query.refetch}
          />
        ) : effective === "holdout" ? (
          <div className="heldout-list">
            {query.data?.holdout.map((row) => (
              <button key={row.id} onClick={() => setJob(row)}>
                <div>
                  <strong>{row.id}</strong>
                  <span>{[...row.fn, ...row.fp].join(", ")}</span>
                </div>
                <Pill tone="warn">{row.fn.length} required missed</Pill>
                <ArrowRight size={16} />
              </button>
            ))}
          </div>
        ) : items?.length ? (
          <div
            className="table-scroll"
            tabIndex={0}
            role="region"
            aria-label="Error investigation table"
          >
            <table>
              <thead>
                <tr>
                  <th>Job</th>
                  <th>Skill</th>
                  <th>Error type</th>
                  <th>Observed issue</th>
                  <th>Resolution</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.jd_id + item.skill + item.pattern}>
                    <td className="mono">{item.jd_id}</td>
                    <td>
                      <button
                        className="text-link"
                        onClick={() => setSelected(item)}
                      >
                        {item.skill}
                      </button>
                    </td>
                    <td>{patternNames[item.pattern]}</td>
                    <td>{item.diagnosis}</td>
                    <td>
                      <Pill
                        tone={
                          item.combined_outcome === "resolved" ? "good" : "warn"
                        }
                      >
                        {item.combined_outcome}
                      </Pill>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <State empty="No errors match this view." />
        )}
      </div>
      {selected && (
        <Dialog
          drawer
          title={selected.jd_id + " · " + selected.skill}
          close={() => setSelected(null)}
        >
          <div className="drawer-content">
            <Pill
              tone={selected.combined_outcome === "resolved" ? "good" : "warn"}
            >
              {selected.combined_outcome}
            </Pill>
            {[
              ["Original predictions", selected.original_predictions],
              ["Expected outcome", selected.expected],
              ["Diagnosis", selected.diagnosis],
              ["Proposed correction", selected.proposed_action],
              ["Where it applies", selected.applicability],
              ["Regression risk", selected.regression_risk],
            ].map(([label, value]) => (
              <section key={label}>
                <h3>{label}</h3>
                <p>{value}</p>
              </section>
            ))}
            <h3>Source evidence</h3>
            <Evidence text={selected.evidence} />
          </div>
        </Dialog>
      )}
      {job && (
        <Dialog
          drawer
          title={job.id + " · Holdout discrepancy"}
          close={() => setJob(null)}
        >
          <div className="drawer-content">
            <Evidence text={job.description} />
            <h3>Missed required skills</h3>
            <Tags values={job.fn} tone="warn" />
            <h3>Unsupported skills</h3>
            <Tags values={job.fp} tone="alert" />
            <h3>Extractor output</h3>
            <Tags values={job.optimized.map((s) => s.skill)} />
            <p className="muted">
              Unseen synthetic case.{" "}
              {job.review.length
                ? job.review.map((i) => i.reason).join(". ")
                : "The extractor raised no review flags."}
            </p>
          </div>
        </Dialog>
      )}
    </>
  );
}
