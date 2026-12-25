import { useState } from "react";
import { Download, Flag, LockKeyhole, Plus, Trash2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { api, apiHref, stageNames, useApi, useSummary } from "./data";
import type { QueueItem, Review as ReviewData, Skill } from "./data";
import { Evidence, Heading, Pill, State } from "./ui";

function Editor({
  record,
  taxonomy,
}: {
  record: ReviewData;
  taxonomy: string[];
}) {
  const client = useQueryClient();
  const latest = record.events.at(-1);
  const [skills, setSkills] = useState<Skill[]>(latest?.skills ?? []);
  const [reviewer, setReviewer] = useState(latest?.reviewer ?? "");
  const [comment, setComment] = useState("");
  const [attested, setAttested] = useState(false);
  const [quote, setQuote] = useState<string | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);
  function change(index: number, entry: Partial<Skill>) {
    setSkills((v) => v.map((s, i) => (i === index ? { ...s, ...entry } : s)));
  }
  async function save(action: string) {
    setBusy(true);
    setError(null);
    try {
      const revision = await api<ReviewData>("/reviews/" + record.id, {
        method: "POST",
        body: JSON.stringify({
          action,
          version: latest?.version ?? 0,
          reviewer,
          comment,
          skills,
          attested,
        }),
      });
      client.setQueryData(["/reviews/" + record.id], revision);
      void client.invalidateQueries({ queryKey: ["/reviews"] });
      void client.invalidateQueries({ queryKey: ["/summary"] });
      void client.invalidateQueries({
        predicate: (q) => String(q.queryKey[0]).startsWith("/records?"),
      });
    } catch (cause) {
      setError(
        cause instanceof Error ? cause : new Error("Could not save review."),
      );
      if (cause instanceof Error && "status" in cause && cause.status === 409)
        void client.invalidateQueries({ queryKey: ["/reviews/" + record.id] });
    } finally {
      setBusy(false);
    }
  }
  const canSave =
    /^[a-zA-Z0-9_-]{2,32}$/.test(reviewer) && !!comment.trim() && !busy;
  return (
    <section className="surface pad review-editor">
      <div className="section-head">
        <div>
          <h2>
            {record.id} · {record.title}
          </h2>
          <p>
            {latest
              ? "Adjudication after independent annotation"
              : "Stage 1 · Record your annotation before viewing the reference"}
          </p>
        </div>
        <Pill tone={latest ? "good" : "neutral"}>
          {latest ? stageNames[latest.stage] : "Blind annotation"}
        </Pill>
      </div>
      <Evidence text={record.description} quote={quote} />
      {record.reference && (
        <div className="reference-area">
          <h3>Frozen reference</h3>
          <div className="tags">
            {record.reference.map((s) => (
              <button
                key={s.skill}
                onClick={() => setQuote(s.evidence)}
                className="btn"
              >
                {s.skill} · {s.modality}
              </button>
            ))}
          </div>
          {record.notes.map((n) => (
            <p className="muted" key={n}>
              {n}
            </p>
          ))}
        </div>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void save(latest ? "edit" : "blind");
        }}
      >
        <div className="section-head">
          <h3>{latest ? "Adjudicated skills" : "Your skills"}</h3>
          <button
            type="button"
            className="btn"
            disabled={!taxonomy.length || busy}
            onClick={() =>
              setSkills((v) => [
                ...v,
                {
                  skill:
                    taxonomy.find(
                      (name) => !v.some((item) => item.skill === name),
                    ) ?? taxonomy[0],
                  modality: "required",
                  evidence: "",
                },
              ])
            }
          >
            <Plus size={16} /> Add skill
          </button>
        </div>
        {skills.map((item, i) => (
          <div className="skill-edit" key={i}>
            <label>
              Skill {i + 1}
              <select
                value={item.skill}
                onChange={(e) => change(i, { skill: e.target.value })}
              >
                {taxonomy.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
            <label>
              Classification
              <select
                value={item.modality}
                onChange={(e) =>
                  change(i, {
                    modality: e.target.value as Skill["modality"],
                    alternative_group: null,
                    note: null,
                  })
                }
              >
                <option value="required">Required</option>
                <option value="optional">Optional</option>
              </select>
            </label>
            <label>
              Verbatim evidence
              <input
                value={item.evidence}
                maxLength={2000}
                onFocus={() => setQuote(item.evidence)}
                onChange={(e) => {
                  change(i, { evidence: e.target.value });
                  setQuote(e.target.value);
                }}
              />
            </label>
            <button
              className="icon-btn"
              type="button"
              aria-label={"Remove skill " + (i + 1)}
              onClick={() =>
                setSkills((v) => v.filter((_, index) => index !== i))
              }
            >
              <Trash2 size={16} />
            </button>
          </div>
        ))}
        <div className="field-pair">
          <label>
            Reviewer ID
            <input
              placeholder="reviewer-01"
              maxLength={32}
              value={reviewer}
              onChange={(e) => setReviewer(e.target.value)}
            />
          </label>
          <label>
            Review comment
            <input
              maxLength={2000}
              placeholder="Record the reasoning for your decision"
              value={comment}
              onChange={(e) => setComment(e.target.value)}
            />
          </label>
        </div>
        {latest && (
          <label className="row review-attestation">
            <input
              type="checkbox"
              checked={attested}
              onChange={(e) => setAttested(e.target.checked)}
            />
            I personally reviewed the source and final annotations.
          </label>
        )}
        {error && <State error={error} />}
        <div className="row form-actions">
          {latest && (
            <>
              <button
                className="btn"
                type="button"
                disabled={!canSave}
                onClick={() => void save("flag")}
              >
                <Flag size={15} /> Flag
              </button>
              <button
                className="btn"
                type="button"
                disabled={!canSave || !attested}
                onClick={() => void save("reject")}
              >
                Reject all tags
              </button>
              <button
                className="btn"
                type="button"
                disabled={!canSave || !attested}
                onClick={() => void save("accept")}
              >
                Accept reference
              </button>
            </>
          )}
          <button
            className="btn primary"
            disabled={!canSave || (!!latest && !attested)}
          >
            {busy ? "Saving…" : latest ? "Save edits" : "Save blind annotation"}
          </button>
        </div>
      </form>
      {record.events.length > 0 && (
        <div className="review-history">
          <h3>Review history</h3>
          {[...record.events].reverse().map((e) => (
            <div key={e.version}>
              <Pill>{stageNames[e.stage]}</Pill>
              <strong>{e.reviewer}</strong>
              <small>{new Date(e.created).toLocaleString()}</small>
              <p>{e.comment}</p>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
export default function Review() {
  const summary = useSummary();
  const publicDemo = summary.data?.public;
  const queue = useApi<QueueItem[]>("/reviews", publicDemo === false);
  const names = useApi<string[]>("/taxonomy", publicDemo === false);
  const [selected, setSelected] = useState("");
  const [stage, setStage] = useState("");
  const rows = queue.data?.filter((r) => !stage || r.stage === stage);
  const id = rows?.some((r) => r.id === selected) ? selected : rows?.[0]?.id;
  const record = useApi<ReviewData>("/reviews/" + id, !!id);
  const done = queue.data?.filter((r) => r.stage === "completed").length ?? 0;
  return (
    <>
      <Heading
        title="Human review"
        detail="Annotate independently, adjudicate against the frozen reference, and preserve an audit trail."
        actions={
          publicDemo === false && (
            <a className="btn" href={apiHref("/reviews/export.jsonl")}>
              <Download size={16} /> Export decisions
            </a>
          )
        }
      />
      {summary.isPending || summary.error ? (
        <State
          loading={summary.isPending}
          error={summary.error}
          retry={summary.refetch}
        />
      ) : publicDemo ? (
        <section className="surface pad">
          <div className="section-head">
            <h2>Private review workspace</h2>
            <LockKeyhole size={20} />
          </div>
          <p>
            The local Studio supports prediction-blind annotation, versioned
            adjudication, and JSONL export.
          </p>
          <p className="muted">
            The public demo shows aggregate verification progress. Official job
            text and review decisions are available in local mode.
          </p>
        </section>
      ) : (
        <>
          <div className="callout">
            <strong>
              {done} of {queue.data?.length ?? "—"} locally adjudicated
            </strong>
            <span>
              {" "}
              · The frozen benchmark retains its independent verification count.
            </span>
          </div>
          <div className="review-grid">
            <aside className="surface pad">
              <label>
                Queue status
                <select
                  value={stage}
                  onChange={(e) => setStage(e.target.value)}
                >
                  <option value="">All jobs</option>
                  {["pending", "annotated", "flagged", "completed"].map((s) => (
                    <option key={s} value={s}>
                      {stageNames[s]}
                    </option>
                  ))}
                </select>
              </label>
              {queue.error ? (
                <State error={queue.error} retry={queue.refetch} />
              ) : (
                <div
                  className="review-queue"
                  role="region"
                  aria-label="Review queue"
                >
                  {rows?.map((r) => (
                    <button
                      key={r.id}
                      aria-current={id === r.id ? "true" : undefined}
                      onClick={() => setSelected(r.id)}
                    >
                      <strong>
                        {r.id} <span>{r.title}</span>
                      </strong>
                      <small>{stageNames[r.stage]}</small>
                    </button>
                  ))}
                </div>
              )}
            </aside>
            {record.data ? (
              <Editor
                key={
                  record.data.id +
                  String(record.data.events.at(-1)?.version ?? 0)
                }
                record={record.data}
                taxonomy={names.data ?? []}
              />
            ) : (
              <State
                loading={queue.isPending || record.isFetching}
                error={record.error}
                retry={record.error ? record.refetch : undefined}
                empty="No jobs match this queue."
              />
            )}
          </div>
        </>
      )}
    </>
  );
}
