import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdir } from "node:fs/promises";

const screens = [
  ["/", "landing"],
  ["/studio", "overview"],
  ["/studio/extract", "playground"],
  ["/studio/datasets", "datasets"],
  ["/studio/errors", "errors"],
  ["/studio/experiments", "experiments"],
  ["/studio/review", "review"],
  ["/studio/performance", "performance"],
  ["/studio/docs", "documentation"],
];
test("responsive visual evidence", async ({ page }) => {
  test.setTimeout(120000);
  await mkdir("../screenshots", { recursive: true });
  for (const width of [1440, 1280, 1024, 768, 390]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1000 });
    const pages =
      width === 1440 || width === 390
        ? screens
        : screens.filter(([, name]) =>
            ["overview", "playground", "datasets"].includes(name),
          );
    for (const [path, name] of pages) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      if (name === "playground") {
        await page.getByRole("button", { name: "Run extraction" }).click();
        await page.getByRole("button", { name: /Microsoft Excel/ }).click();
        await expect(page.locator("mark")).toBeVisible();
      }
      await page.evaluate(() => document.fonts.ready);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
        name + " at " + width,
      ).toBeLessThanOrEqual(width + 1);
      await page.screenshot({
        path: "../screenshots/" + name + "-" + width + ".png",
        fullPage: true,
        animations: "disabled",
      });
    }
  }
  await page.goto("/studio");
  await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("link", { name: "Experiment Lab" }).click();
  await expect(
    page.getByRole("heading", { name: "Experiment lab" }),
  ).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/studio");
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await page.screenshot({
    path: "../screenshots/overview-dark-1440.png",
    fullPage: true,
    animations: "disabled",
  });
});

test("navigation, keyboard palette, theme and focus restoration", async ({
  page,
}) => {
  await page.goto("/studio");
  await expect(
    page.getByRole("heading", { name: "Reliability overview" }),
  ).toBeVisible();
  await page.keyboard.press("Control+k");
  await page.getByRole("textbox", { name: "Filter pages" }).fill("performance");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/performance$/);
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Search pages" }).click();
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("button", { name: "Search pages" }),
  ).toBeFocused();
  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  await page.getByRole("link", { name: "Dataset Explorer" }).click();
  await expect(page).toHaveURL(/datasets$/);
});
test("live extraction highlights source text and adds session timing", async ({
  page,
}) => {
  await page.goto("/studio/extract");
  await page.getByRole("button", { name: "Run extraction" }).click();
  await expect(
    page.getByRole("heading", { name: "Unknown tags" }),
  ).toBeVisible();
  await page.getByRole("button", { name: /Microsoft Excel/ }).click();
  await expect(page.locator("mark")).toContainText("Microsoft Excel");
  await expect(page.getByText("Analytics", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Performance", exact: true }).click();
  await expect(
    page.getByRole("region", { name: "Live requests" }),
  ).toContainText("deterministic");
});
test("loading, network error and retry", async ({ page }) => {
  let first = true;
  await page.route("**/api/extract", async (route) => {
    if (first) {
      first = false;
      await new Promise((resolve) => setTimeout(resolve, 400));
      await route.fulfill({
        status: 503,
        json: { detail: "Provider service is temporarily unavailable." },
      });
    } else await route.continue();
  });
  await page.goto("/studio/extract");
  await page.getByRole("button", { name: "Run extraction" }).click();
  await expect(
    page.getByRole("button", { name: "Cancel", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("alert")).toContainText(
    "temporarily unavailable",
  );
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(
    page.getByRole("heading", { name: "Required skills" }),
  ).toBeVisible();
});
test("dataset filtering, export and evidence drawer", async ({ page }) => {
  await page.goto("/studio/datasets");
  await expect(
    page.getByRole("region", { name: "Dataset table" }),
  ).toBeVisible();
  await page.getByRole("textbox", { name: "Search jobs" }).fill("JD024");
  await page.getByRole("combobox", { name: "Error type" }).selectOption("fn");
  await expect(page.getByText("1–1 of 1 jobs")).toBeVisible();
  await page.getByRole("button", { name: "JD024", exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText("Content Writing");
  await page.getByRole("button", { name: "Close dialog" }).click();
  const promise = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export CSV" }).click();
  expect((await promise).suggestedFilename()).toBe("studio-records.csv");
  await page.getByRole("textbox", { name: "Search jobs" }).fill("xxyyzz");
  await expect(page.getByText("No jobs match these filters.")).toBeVisible();
});
test("experiment arm selection and genuine holdout result", async ({
  page,
}) => {
  await page.goto("/studio/experiments");
  await page.getByRole("combobox", { name: "Dataset" }).selectOption("holdout");
  await expect(
    page.getByRole("region", { name: "Experiment results" }),
  ).toContainText("76%");
  await page
    .getByRole("button", { name: "Evidence filter", exact: true })
    .click();
  await expect(
    page.getByRole("region", { name: "Experiment results" }),
  ).toContainText("Evidence filter");
});
test("blind review and adjudication persist with stale-write protection", async ({
  page,
  request,
}) => {
  await page.goto("/studio/review");
  await page.getByRole("button", { name: /JD024/ }).click();
  await expect(page.getByText("Stage 1", { exact: false })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Frozen reference" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Add skill" }).click();
  await page
    .getByRole("combobox", { name: "Skill 1" })
    .selectOption("Content Writing");
  const description = await page
    .locator(".review-editor .evidence")
    .textContent();
  const writing = description?.match(/[^.]*write[^.]*\./i)?.[0].trim();
  expect(writing).toBeTruthy();
  await page.getByRole("textbox", { name: "Verbatim evidence" }).fill(writing!);
  await page.getByRole("textbox", { name: "Reviewer ID" }).fill("studio-test");
  await page
    .getByRole("textbox", { name: "Review comment" })
    .fill("Independent reading of the role.");
  await page.getByRole("button", { name: "Save blind annotation" }).click();
  await expect(
    page.getByRole("heading", { name: "Frozen reference" }),
  ).toBeVisible();
  await page
    .getByRole("textbox", { name: "Review comment" })
    .fill("Reviewed the difference in wording.");
  await expect(
    page.getByRole("button", { name: "Accept reference" }),
  ).toBeDisabled();
  await page.getByRole("checkbox", { name: /personally reviewed/ }).check();
  await page.getByRole("button", { name: "Accept reference" }).click();
  await expect(page.getByText("1 of 50 locally adjudicated")).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: /JD024/ }).click();
  await expect(
    page.getByText("Reviewed the difference in wording."),
  ).toBeVisible();
  const stale = await request.post("/api/reviews/JD024", {
    data: {
      version: 0,
      action: "edit",
      reviewer: "studio-test",
      comment: "Stale",
      skills: [],
    },
  });
  expect(stale.status()).toBe(409);
  const exportData = await request.get("/api/reviews/export.jsonl");
  expect(await exportData.text()).toContain('"source":"human_reviewed"');
});
test("principal pages pass automated WCAG A and AA checks", async ({
  page,
}) => {
  for (const path of ["/", "/studio", "/studio/extract", "/studio/review"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(
      results.violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
      path,
    ).toEqual([]);
  }
});
