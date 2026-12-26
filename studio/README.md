# Studio setup

Build and start the demo from the repository root using the [setup commands](../README.md#run-it-locally). With `STUDIO_PUBLIC=1` the server allows synthetic records and aggregate comparisons, and disables the original record endpoints, review writes, and provider calls. Bind the demo to loopback for local use.

## Cloudflare Pages and Render

Set `VITE_PUBLIC_DEMO=1` and run `npm --prefix studio/web run build`. With `STUDIO_PUBLIC=1`, run `python -m studio.build_pages_data studio/web/dist` from the repository root. This adds the recorded dashboard responses to the static release. Run `wrangler pages deploy dist --project-name skill-reliability-studio --branch main` from `studio/web` so Wrangler also bundles the API gateway in `functions/`.

The Pages build serves recorded metrics directly and forwards public live requests to Render over HTTPS. The Playground checks that Render is ready before sending an extraction. Render Free spins down when idle, so the first live extraction or dataset request can take longer. The dashboard loads independently of that wait.

## Optional private workspace

Use a separate trusted local workspace with the authorized official inputs, frozen reference, and corresponding private evaluation artifacts. The unchanged API expects the original artifacts under `data/`, `annotations/`, `results/`, and `engineering/results/`. The private browser test runner starts its own loopback server and isolated database.

The review store defaults to `studio/var/reviews.sqlite` and can be redirected with `STUDIO_DB`. Save an independent label before opening the reference, adjudicate against the description, and export completed decisions. A shared review deployment requires user authentication and per-reviewer authorization.

For optional provider assistance, install the `ai` and either `google` or `openai` extras. Supply the provider credential in the server environment, and set `STUDIO_PROVIDER` to `google_genai` or `openai` and `STUDIO_MODEL` to an available model. The deterministic demo and evaluator run without provider credentials.

[Architecture diagram](architecture.md) · [Verification and reproduction](../docs/verification.md)
