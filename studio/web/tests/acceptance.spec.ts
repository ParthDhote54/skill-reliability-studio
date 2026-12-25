import { expect, test } from "@playwright/test";
import { mkdir, readFile, writeFile } from "node:fs/promises";

const audit = "../../release-audit";
const screenshotPaths = [
  "/",
  "/studio",
  "/studio/extract",
  "/studio/datasets",
  "/studio/errors",
  "/studio/experiments",
  "/studio/review",
  "/studio/performance",
  "/studio/docs",
];
const pageNames = [
  "landing",
  "overview",
  "playground",
  "datasets",
  "errors",
  "experiments",
  "review",
  "performance",
  "docs",
];

async function record(
  name: string,
  started: number,
  browser: string,
  steps: string[],
) {
  await mkdir(audit + "/scenarios", { recursive: true });
  await writeFile(
    audit + "/scenarios/" + browser + "-" + name + ".json",
    JSON.stringify(
      {
        scenario: name,
        browser,
        outcome: "PASS",
        milliseconds: Math.round(performance.now() - started),
        steps,
      },
      null,
      2,
    ),
  );
}

test("Final visual matrix", async ({ page }) => {
  test.setTimeout(160000);
  const directory = audit + "/screenshots";
  await mkdir(directory, { recursive: true });
  for (const width of [1920, 1440, 1280, 1024, 768, 390, 360]) {
    await page.setViewportSize({ width, height: 900 });
    for (const [i, path] of screenshotPaths.entries()) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
        path + " " + width,
      ).toBeLessThanOrEqual(width + 1);
      if ([1440, 360].includes(width)) {
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({
          path: directory + "/" + pageNames[i] + "-" + width + "-light.png",
          animations: "disabled",
        });
        if (width === 1440) {
          await page
            .getByRole("button", { name: "Switch to dark theme" })
            .click();
          await page.screenshot({
            path: directory + "/" + pageNames[i] + "-" + width + "-dark.png",
            animations: "disabled",
          });
          await page
            .getByRole("button", { name: "Switch to light theme" })
            .click();
        }
      }
    }
  }
});

test("Keyboard, reduced motion, and request cancellation", async ({
  page,
  browserName,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/studio/extract");
  const button = page.getByRole("button", { name: "Run extraction" });
  await expect(button).toBeVisible();
  const skip = page.getByRole("link", { name: "Skip to content" });
  if (browserName === "webkit") {
    // The Windows WebKit harness does not include links in its default Tab sequence.
    await skip.focus();
  } else {
    await page.keyboard.press("Tab");
  }
  await expect(skip).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  expect(
    await button.evaluate((node) => getComputedStyle(node).transitionDuration),
  ).toBe("0s");
  const pending = page.waitForRequest("**/api/extract");
  let release: () => void = () => {};
  const cancelled = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/extract", async (route) => {
    await cancelled;
    await route.abort().catch(() => {});
  });
  await button.click();
  await pending;
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  release();
  await expect(
    page.getByRole("heading", { name: "Evidence appears here" }),
  ).toBeVisible();
  await page.unrouteAll({ behavior: "wait" });
  await button.click();
  await expect(
    page.getByRole("heading", { name: "Required skills" }),
  ).toBeVisible();
});

test("Workflow A — reliability decision", async ({ page, browserName }) => {
  const started = performance.now();
  await page.goto("/");
  await page.getByRole("link", { name: "Launch Studio" }).first().click();
  await expect(
    page.getByRole("heading", { name: "Reliability overview" }),
  ).toBeVisible();
  await expect(
    page.getByText("84.3% baseline", { exact: false }),
  ).toBeVisible();
  await expect(page.getByText("99.4%", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("76%", { exact: true }).first()).toBeVisible();
  await expect(
    page.getByText("Normalize approved aliases before taxonomy filtering.", {
      exact: false,
    }),
  ).toBeVisible();
  await expect(page.getByText("Provisional reference")).toBeVisible();
  await record("A", started, browserName, [
    "Open landing",
    "Launch Overview",
    "Read baseline, development and holdout recall and intervention",
  ]);
});

test("Workflow B — unfamiliar job and structured evidence", async ({
  page,
  browserName,
}) => {
  const started = performance.now();
  await page.goto("/studio/extract");
  await page
    .getByRole("textbox", { name: "Source text" })
    .fill(
      "Our team uses Java. Required: Git and SQL. Power BI is optional. Required: TS.",
    );
  await page
    .getByRole("textbox", { name: "Optional tags to audit" })
    .fill("Git; Java; Unlisted");
  await page.getByRole("button", { name: "Run extraction" }).click();
  await expect(
    page.getByRole("heading", { name: "Required skills" }),
  ).toBeVisible();
  await page.getByRole("button", { name: /^Git/ }).click();
  await expect(page.locator("mark")).toContainText("Git and SQL");
  await expect(page.getByRole("button", { name: /^Power BI/ })).toBeVisible();
  await expect(page.getByText("uncertain scope or abbreviation")).toBeVisible();
  await expect(page.getByText("Unlisted", { exact: true })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export JSON" }).click();
  const payload = JSON.parse(
    await readFile(await (await download).path(), "utf-8"),
  );
  expect(payload.skills.map((skill: { skill: string }) => skill.skill)).toEqual(
    ["Git", "Power BI", "SQL"],
  );
  await record("B", started, browserName, [
    "Paste unfamiliar description",
    "Extract",
    "Reveal exact quote",
    "Inspect optional, ambiguous and unknown signals",
    "Export structured JSON",
  ]);
});

test("Workflow C — investigate remaining official error", async ({
  page,
  browserName,
}) => {
  const started = performance.now();
  await page.goto("/studio/errors");
  await page.getByRole("button", { name: "Unresolved", exact: true }).click();
  await page
    .getByRole("button", { name: "Content Writing", exact: true })
    .click();
  const dialog = page.getByRole("dialog");
  for (const label of [
    "Original predictions",
    "Expected outcome",
    "Proposed correction",
    "Source evidence",
    "Regression risk",
  ]) {
    await expect(dialog.getByRole("heading", { name: label })).toBeVisible();
  }
  await page.keyboard.press("Escape");
  await page
    .getByRole("button", { name: "Synthetic holdout", exact: true })
    .click();
  await page.getByRole("button", { name: /H4/ }).click();
  await expect(page.getByRole("dialog")).toContainText("Docker");
  await record("C", started, browserName, [
    "Filter unresolved official ledger",
    "Inspect evidence and correction",
    "Switch to synthetic regressions",
  ]);
});

test("Workflow D — blind save, resume, and attest", async ({
  page,
  browserName,
  request,
}) => {
  const started = performance.now();
  await page.goto("/studio/review");
  await page.getByRole("button", { name: /JD025/ }).click();
  await expect(
    page.getByRole("heading", { name: "Frozen reference" }),
  ).toHaveCount(0);
  const before = await (await request.get("/api/reviews/JD025")).json();
  expect(before.reference).toBeNull();
  expect(JSON.stringify(before)).not.toContain("model_tags");
  await page
    .getByRole("textbox", { name: "Reviewer ID" })
    .fill("acceptance-test");
  await page
    .getByRole("textbox", { name: "Review comment" })
    .fill("Synthetic operator check of the blind stage.");
  await page.getByRole("button", { name: "Save blind annotation" }).click();
  await expect(
    page.getByRole("heading", { name: "Frozen reference" }),
  ).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: /JD025/ }).click();
  await expect(
    page.getByText("Synthetic operator check of the blind stage."),
  ).toBeVisible();
  await page
    .getByRole("textbox", { name: "Review comment" })
    .fill("Automated adjudication contract test.");
  await expect(
    page.getByRole("button", { name: "Accept reference" }),
  ).toBeDisabled();
  await page.getByRole("checkbox", { name: /personally reviewed/ }).check();
  await page.getByRole("button", { name: "Accept reference" }).click();
  await expect(
    page.getByText("Automated adjudication contract test."),
  ).toBeVisible();
  const exported = await (
    await request.get("/api/reviews/export.jsonl")
  ).text();
  expect(exported).toContain('"jd_id":"JD025"');
  await record("D", started, browserName, [
    "Confirm blind API response",
    "Save initial annotation",
    "Reload persisted queue",
    "Attest adjudication",
    "Verify export",
  ]);
});

test("Workflow E — compare equivalent workloads", async ({
  page,
  browserName,
}) => {
  const started = performance.now();
  await page.goto("/studio/experiments");
  await page
    .getByRole("button", { name: "Normalize + filter", exact: true })
    .click();
  await expect(
    page.getByRole("region", { name: "Experiment results" }),
  ).toContainText("92.6%");
  await page.getByRole("combobox", { name: "Dataset" }).selectOption("holdout");
  await expect(
    page.getByText("deliberately noisy synthetic seed tags", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Experiment results" }),
  ).toContainText("76%");
  await page.goto("/studio/performance");
  await expect(
    page.getByText("Baseline timing is evaluation only.", { exact: false }),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Benchmark table" }),
  ).toContainText("Added cost");
  await record("E", started, browserName, [
    "Compare alias-aware gate and combined arms",
    "Switch to holdout",
    "Verify workload explanation and incremental cost",
  ]);
});

test("Workflow F — portfolio walkthrough", async ({ page, browserName }) => {
  const started = performance.now();
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Where the evidence stops" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "How the evaluation works" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Explore evaluation" }).click();
  await expect(
    page.getByRole("heading", { name: "Experiment lab" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Documentation", exact: true }).click();
  await expect(
    page.getByRole("heading", {
      name: "Architecture and operating trade-offs",
    }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Validation and limitations" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Error analysis and validation plan" }),
  ).toBeVisible();
  await record("F", started, browserName, [
    "Read landing proposition and method",
    "Follow evaluation CTA",
    "Inspect architecture and validation limitations",
  ]);
});
