import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import { AlertCircle, Inbox, X } from "lucide-react";
import { Link } from "react-router-dom";
export function Brand() {
  return (
    <Link className="brand" to="/">
      <img src="/studio-mark.svg" width="34" height="34" alt="" />
      <span>
        Skill Reliability<small>STUDIO</small>
      </span>
    </Link>
  );
}
export function Heading({
  title,
  detail,
  actions,
}: {
  title: string;
  detail: string;
  actions?: ReactNode;
}) {
  return (
    <header className="page-title">
      <div>
        <h1>{title}</h1>
        <p>{detail}</p>
      </div>
      {actions}
    </header>
  );
}
export function Pill({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: string;
}) {
  return <span className={"pill " + tone}>{children}</span>;
}
export function State({
  error,
  retry,
  empty,
  loading,
  loadingText = "Loading workspace…",
}: {
  error?: Error | null;
  retry?: () => unknown;
  empty?: string;
  loading?: boolean;
  loadingText?: string;
}) {
  if (loading)
    return (
      <div className="state skeleton" role="status">
        {loadingText}
      </div>
    );
  return (
    <div className="state" role={error ? "alert" : undefined}>
      {error ? <AlertCircle size={20} /> : <Inbox size={20} />}
      <p>{error?.message ?? empty ?? "Nothing to show."}</p>
      {retry && (
        <button className="btn" onClick={() => void retry()}>
          Retry
        </button>
      )}
    </div>
  );
}
export function Dialog({
  children,
  title,
  close,
  drawer = false,
}: {
  children: ReactNode;
  title: string;
  close: () => void;
  drawer?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const previous = document.activeElement as HTMLElement | null;
    dialog.showModal();
    return () => {
      dialog.close();
      previous?.focus();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      className={drawer ? "drawer" : "dialog"}
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <div className="dialog-inner">
        <header className="dialog-head">
          <h2>{title}</h2>
          <button
            className="icon-btn"
            aria-label="Close dialog"
            onClick={close}
          >
            <X size={19} />
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}
export function Evidence({
  text,
  quote,
}: {
  text: string;
  quote?: string | null;
}) {
  const at = quote ? text.indexOf(quote) : -1;
  return (
    <div className="evidence">
      {at < 0 ? (
        text
      ) : (
        <>
          {text.slice(0, at)}
          <mark>{quote}</mark>
          {text.slice(at + (quote?.length ?? 0))}
        </>
      )}
    </div>
  );
}
export function Tags({
  values,
  tone = "neutral",
}: {
  values: string[];
  tone?: string;
}) {
  return (
    <div className="tags">
      {values.length ? (
        values.map((value, index) => (
          <Pill key={value + index} tone={tone}>
            {value}
          </Pill>
        ))
      ) : (
        <span className="muted">None</span>
      )}
    </div>
  );
}
export function Metric({
  name,
  value,
  detail,
}: {
  name: string;
  value: string | number;
  detail: ReactNode;
}) {
  return (
    <div className="metric">
      <span>{name}</span>
      <strong>{value}</strong>
      <small>{detail}</small>
    </div>
  );
}
export function Flow() {
  return (
    <ol className="flow">
      {[
        ["01", "Read the job", "Parse requirement clauses"],
        ["02", "Ground the tags", "Match against the taxonomy"],
        ["03", "Verify evidence", "Check modality and uncertainty"],
        ["04", "Evaluate or review", "Score a frozen reference"],
      ].map(([n, title, body]) => (
        <li key={n}>
          <span>{n}</span>
          <strong>{title}</strong>
          <small>{body}</small>
        </li>
      ))}
    </ol>
  );
}
