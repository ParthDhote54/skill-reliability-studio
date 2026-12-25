import { useState } from "react";
import { armNames, pct, useSummary } from "./data";
import { Heading, Pill, State } from "./ui";
export default function Experiments() {
  const query = useSummary();
  const [sample, setSample] = useState("development");
  const [selected, setSelected] = useState(["baseline", "combined"]);
  const batch = query.data?.samples.find((s) => s.id === sample);
  const rows =
    batch?.experiments.filter((a) => selected.includes(a.experiment)) ?? [];
  return (
    <>
      <Heading
        title="Experiment lab"
        detail="Compare changes on the same sample using the same evaluation policy."
      />
      {!batch ? (
        <State
          loading={query.isPending}
          error={query.error}
          retry={query.refetch}
        />
      ) : (
        <>
          <section className="surface pad experiment-controls">
            <div className="section-head">
              <div>
                <h2>Comparison setup</h2>
                <p>
                  {batch.context} · {batch.experiments[0].descriptions}{" "}
                  descriptions
                </p>
              </div>
              <label>
                Dataset
                <select
                  value={sample}
                  onChange={(e) => setSample(e.target.value)}
                >
                  {query.data?.samples.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="tags">
              {batch.experiments.map((row) => (
                <button
                  className="btn"
                  aria-pressed={selected.includes(row.experiment)}
                  key={row.experiment}
                  onClick={() =>
                    setSelected((current) =>
                      current.includes(row.experiment)
                        ? current.filter((i) => i !== row.experiment)
                        : [...current, row.experiment],
                    )
                  }
                >
                  {armNames[row.experiment]}
                </button>
              ))}
            </div>
          </section>
          {sample !== "development" && (
            <p className="callout">
              The baseline uses deliberately noisy synthetic seed tags. Compare
              methods within this sample.
            </p>
          )}
          {rows.length ? (
            <>
              <div className="surface pad comparison-chart">
                <div className="section-head">
                  <h2>Required-skill scores</h2>
                  <Pill>{batch.name}</Pill>
                </div>
                <div className="legend compact">
                  <span>
                    <i className="indigo" /> Precision
                  </span>
                  <span>
                    <i className="mint" /> Recall
                  </span>
                  <span>
                    <i className="amber" /> F1
                  </span>
                </div>
                {rows.map((row) => (
                  <div className="experiment-chart" key={row.experiment}>
                    <strong>{armNames[row.experiment]}</strong>
                    <div>
                      {(
                        [
                          ["Precision", row.precision],
                          ["Recall", row.recall],
                          ["F1", row.f1],
                        ] as const
                      ).map(([name, value], i) => (
                        <div className="compare-line" key={name}>
                          <div
                            className="track"
                            role="img"
                            aria-label={name + " " + pct(value)}
                          >
                            <span
                              className={["indigo", "mint", "amber"][i]}
                              style={{
                                width: value == null ? "0%" : pct(value),
                              }}
                            />
                          </div>
                          <b>{pct(value)}</b>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
              <div
                className="surface table-scroll"
                tabIndex={0}
                role="region"
                aria-label="Experiment results"
              >
                <table>
                  <thead>
                    <tr>
                      {[
                        "Experiment",
                        "Precision",
                        "Recall",
                        "F1",
                        "Exact",
                        "FP",
                        "FN",
                        "Median ms",
                        "P95 ms",
                        "Calls",
                        "Tokens",
                        "Cost",
                      ].map((head) => (
                        <th key={head}>{head}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => (
                      <tr key={row.experiment}>
                        <td>
                          <strong>{armNames[row.experiment]}</strong>
                        </td>
                        {[
                          pct(row.precision),
                          pct(row.recall),
                          pct(row.f1),
                          pct(row.exact_match_rate),
                          row.fp,
                          row.fn,
                          row.median_batch_ms,
                          row.p95_batch_ms,
                          row.incremental_model_calls,
                          row.incremental_tokens,
                          row.incremental_usd == null
                            ? "—"
                            : "$" + row.incremental_usd.toFixed(2),
                        ].map((v, i) => (
                          <td key={i} className="mono">
                            {v}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <State empty="Select an experiment to display its results." />
          )}
        </>
      )}
    </>
  );
}
