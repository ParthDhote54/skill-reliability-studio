const renderOrigin = "https://skill-reliability-studio.onrender.com";
const readPaths = new Set([
  "/api/health",
  "/api/records",
  "/api/records.csv",
  "/api/openapi.json",
]);
const publicSamples = new Set(["challenge", "transfer", "holdout"]);
const extractionPath = "/api/extract";
const unavailable = "The live API may still be starting. Please retry.";

const responseHeaders = {
  "Cache-Control": "no-store",
  "X-Content-Type-Options": "nosniff",
};

function errorResponse(status, detail, extraHeaders = {}) {
  return Response.json(
    { detail },
    {
      status,
      headers: { ...responseHeaders, ...extraHeaders },
    },
  );
}

export async function onRequest({ request }) {
  const url = new URL(request.url);
  const { pathname, searchParams } = url;
  const extracting = pathname === extractionPath;
  if (pathname === "/api/reviews" || pathname.startsWith("/api/reviews/")) {
    return errorResponse(
      403,
      "Review decisions are available only in a private workspace.",
    );
  }
  if (!extracting && !readPaths.has(pathname)) {
    return errorResponse(404, "Resource not found.");
  }
  const method = extracting ? "POST" : "GET";
  if (request.method !== method) {
    return errorResponse(405, "Method not allowed.", { Allow: method });
  }
  const csv = pathname === "/api/records.csv";
  if (csv || pathname === "/api/records") {
    const samples = searchParams.getAll("sample");
    if (samples.length !== 1 || !publicSamples.has(samples[0])) {
      return errorResponse(
        404,
        "Dataset records are unavailable in this workspace.",
      );
    }
  }

  const headers = new Headers({
    Accept: csv ? "text/csv" : "application/json",
  });
  if (extracting) {
    const origin = request.headers.get("Origin");
    if (origin && origin !== url.origin) {
      return errorResponse(403, "Cross-origin extraction is disabled.");
    }
    const contentType = request.headers.get("Content-Type");
    if (
      contentType?.split(";", 1)[0].trim().toLowerCase() !== "application/json"
    ) {
      return errorResponse(415, "Send extraction input as JSON.");
    }
    if (Number(request.headers.get("Content-Length")) > 196608) {
      return errorResponse(413, "Request body is too large.");
    }
    headers.set("Content-Type", "application/json");
  }

  const timeout = AbortSignal.timeout(80000);
  let upstream;
  try {
    upstream = await fetch(new URL(pathname + url.search, renderOrigin), {
      method,
      headers,
      body: extracting ? request.body : undefined,
      redirect: "manual",
      signal: timeout,
    });
  } catch {
    return errorResponse(timeout.aborted ? 504 : 502, unavailable);
  }

  const mediaType = upstream.headers.get("Content-Type")?.split(";", 1)[0];
  if (mediaType !== "application/json" && !(csv && mediaType === "text/csv")) {
    await upstream.body?.cancel();
    return errorResponse(503, unavailable);
  }
  const outgoing = new Headers(responseHeaders);
  outgoing.set("Content-Type", upstream.headers.get("Content-Type"));
  if (csv && upstream.ok) {
    outgoing.set(
      "Content-Disposition",
      'attachment; filename="studio-records.csv"',
    );
  }
  return new Response(upstream.body, {
    status: upstream.status,
    headers: outgoing,
  });
}
