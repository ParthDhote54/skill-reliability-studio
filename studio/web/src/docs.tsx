import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { apiHref, useApi } from "./data";
import type { Document } from "./data";
import { Flow, Heading, State } from "./ui";
const endpoints = [
  [
    "GET",
    "/api/summary",
    "Dataset summaries, benchmark arms, and workspace settings.",
  ],
  [
    "POST",
    "/api/extract",
    "Extract skills from description, mode, and optional predictions.",
  ],
  [
    "GET",
    "/api/records?sample=holdout",
    "Inspect jobs and their evidence. CSV export applies the same filters.",
  ],
  [
    "GET",
    "/api/errors",
    "Recorded error investigations and held-out discrepancies.",
  ],
  [
    "GET / POST",
    "/api/reviews/{id}",
    "Private review history and versioned annotation decisions.",
  ],
  ["GET", "/api/taxonomy", "Skill filter options for the current workspace."],
];
export default function Docs() {
  const query = useApi<Document[]>("/documents");
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState("");
  const section = params.get("section") ?? "architecture";
  const entries = [
    ...(query.data ?? []),
    { id: "api", title: "API reference", text: endpoints.flat().join(" ") },
  ];
  const visible = entries.filter((d) =>
    (d.title + " " + d.text).toLowerCase().includes(search.toLowerCase()),
  );
  const current = visible.find((d) => d.id === section) ?? visible[0];
  return (
    <>
      <Heading
        title="Documentation"
        detail="How extraction, scoring, review, and deployment work."
      />
      <div className="docs-grid">
        <aside className="surface pad">
          <label>
            Search documentation
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search methods or endpoints"
            />
          </label>
          <nav aria-label="Documentation sections">
            {visible.map((d) => (
              <button
                aria-current={current?.id === d.id ? "page" : undefined}
                key={d.id}
                onClick={() => setParams({ section: d.id })}
              >
                {d.title}
              </button>
            ))}
          </nav>
        </aside>
        <article className="surface pad prose">
          {query.error || query.isPending ? (
            <State
              loading={query.isPending}
              error={query.error}
              retry={query.refetch}
            />
          ) : !current ? (
            <State empty="No documentation matches." />
          ) : current.id === "api" ? (
            <>
              <h2>API reference</h2>
              {endpoints.map(([method, path, detail]) => (
                <section key={path}>
                  <h3>
                    <code>
                      {method} {path}
                    </code>
                  </h3>
                  <p>{detail}</p>
                </section>
              ))}
              <p>
                <a href={apiHref("/openapi.json")}>OpenAPI contract</a>
              </p>
            </>
          ) : (
            <>
              {current.id === "architecture" && <Flow />}
              <Markdown
                remarkPlugins={[remarkGfm]}
                components={{
                  h1: ({ children }) => <h2>{children}</h2>,
                  a: ({ href, children }) =>
                    href?.startsWith("../results/") ? (
                      <Link to="/studio/errors">{children}</Link>
                    ) : (
                      <a href={href}>{children}</a>
                    ),
                }}
              >
                {current.text}
              </Markdown>
            </>
          )}
        </article>
      </div>
    </>
  );
}
