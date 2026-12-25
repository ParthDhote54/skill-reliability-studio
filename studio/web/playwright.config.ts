import { defineConfig } from "@playwright/test";
import { existsSync } from "node:fs";
const systemChrome = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const executablePath =
  process.env.STUDIO_CHROME ||
  (existsSync(systemChrome) ? systemChrome : undefined);
const port = process.env.STUDIO_TEST_PORT || "43861";
const baseURL = "http://127.0.0.1:" + port;
const browserName =
  process.env.STUDIO_BROWSER === "firefox"
    ? "firefox"
    : process.env.STUDIO_BROWSER === "webkit"
      ? "webkit"
      : "chromium";
export default defineConfig({
  testDir: "./tests",
  workers: 2,
  timeout: 45000,
  reporter: "list",
  outputDir: "test-results/" + browserName,
  use: {
    baseURL,
    browserName,
    launchOptions: browserName === "chromium" ? { executablePath } : {},
    trace: "retain-on-failure",
  },
});
