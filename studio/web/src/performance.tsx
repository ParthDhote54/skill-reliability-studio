import { readRuns, useSummary, armNames } from "./data";
import { Heading, Metric, Pill, State } from "./ui";
import { Link } from "react-router-dom";
export default function Performance() {
  const query = useSummary();
  const runs = readRuns();
  const sorted = runs.map((r) => r.elapsed_ms).sort((a, b) => a - b);
  const median = sorted.length
    ? (sorted[Math.floor((sorted.length - 1) / 2)] +
        sorted[Math.floor(sorted.length / 2)]) /
      2
    : null;
  const batch = query.data?.samples[0];
  return (
    <>
      <Heading
        title="Performance and cost"
        detail="Recorded benchmarks and live measurements from this browser session."
        actions={
          <Link className="btn primary" to="/studio/extract">
            Run extraction
          </Link>
        }
      />
      <section className="surface pad">
        <div className="section-head">
          <div>
            <h2>Recorded benchmark</h2>
            <p>
              Official development · in-memory batches of{" "}
              {batch?.experiments[0].descriptions ?? "—"} jobs ·{" "}
              {batch?.experiments[0].repetitions ?? "—"} repetitions
            </p>
          </div>
          <Pill>Offline evaluation</Pill>
        </div>
        {batch ? (
          <div
            className="table-scroll"
            tabIndex={0}
            role="region"
            aria-label="Benchmark table"
          >
            <table>
              <thead>
                <tr>
                  {[
                    "Experiment",
                    "Median batch",
                    "P95 batch",
                    "Peak Python allocation",
                    "Added calls",
                    "Added tokens",
                    "Added cost",
                  ].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {batch.experiments.map((a) => (
                  <tr key={a.experiment}>
                    <td>{armNames[a.experiment]}</td>
                    <td>{a.median_batch_ms} ms</td>
                    <td>{a.p95_batch_ms} ms</td>
                    <td>{(a.peak_python_bytes / 1024).toFixed(1)} KiB</td>
                    <td>{a.incremental_model_calls}</td>
                    <td>{a.incremental_tokens}</td>
                    <td>${a.incremental_usd.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <State
            loading={query.isPending}
            error={query.error}
            retry={query.refetch}
          />
        )}
        <p className="muted">
          Baseline timing is evaluation only. Combined timing covers extraction
          and evaluation. Timing excludes startup, file I/O, taxonomy
          compilation, and original model inference.
        </p>
      </section>
      <section className="surface pad bottom">
        <div className="section-head">
          <div>
            <h2>Live extraction</h2>
            <p>Successful Playground requests in this tab</p>
          </div>
        </div>
        {runs.length ? (
          <>
            <div className="metrics-grid three">
              <Metric
                name="Requests"
                value={runs.length}
                detail="Current session"
              />
              <Metric
                name="Median API extraction"
                value={median?.toFixed(2) + " ms"}
                detail="Server processing time"
              />
              <Metric
                name="P95 API extraction"
                value={sorted[Math.ceil(sorted.length * 0.95) - 1] + " ms"}
                detail="Nearest rank"
              />
            </div>
            <div
              className="table-scroll"
              tabIndex={0}
              role="region"
              aria-label="Live requests"
            >
              <table>
                <thead>
                  <tr>
                    {[
                      "Time",
                      "Mode",
                      "Processing",
                      "Calls",
                      "Tokens",
                      "Cost",
                    ].map((x) => (
                      <th key={x}>{x}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {runs.map((r, i) => (
                    <tr key={r.at + i}>
                      <td>{new Date(r.at).toLocaleTimeString()}</td>
                      <td>{r.mode}</td>
                      <td>{r.elapsed_ms} ms</td>
                      <td>{r.calls}</td>
                      <td>{r.tokens ?? "Unavailable"}</td>
                      <td>
                        {r.cost_usd == null
                          ? "Unavailable"
                          : "$" + r.cost_usd.toFixed(2)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <State empty="Run extraction in the Playground to record a live measurement." />
        )}
      </section>
    </>
  );
}
