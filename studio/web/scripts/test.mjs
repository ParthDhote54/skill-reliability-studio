import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { createServer } from "node:net";
import { once } from "node:events";
import { fileURLToPath } from "node:url";

const web = fileURLToPath(new URL("../", import.meta.url));
const root = fileURLToPath(new URL("../../../", import.meta.url));
const probe = createServer();
probe.listen(0, "127.0.0.1");
await once(probe, "listening");
const port = String(probe.address().port);
probe.close();
await once(probe, "close");

const server = spawn(
  process.env.STUDIO_PYTHON || "python",
  [
    "-m",
    "uvicorn",
    "studio.server:app",
    "--host",
    "127.0.0.1",
    "--port",
    port,
    "--no-access-log",
  ],
  {
    cwd: root,
    stdio: "inherit",
    windowsHide: true,
    env: {
      ...process.env,
      STUDIO_DB: "studio/var/test-" + randomUUID() + ".sqlite",
      STUDIO_PUBLIC: "0",
      STUDIO_PROVIDER: "",
    },
  },
);
const serverExit = once(server, "exit");
try {
  const deadline = Date.now() + 40000;
  for (;;) {
    if (server.exitCode !== null || Date.now() >= deadline)
      throw new Error("The isolated Studio API failed to start.");
    const healthy = await fetch("http://127.0.0.1:" + port + "/api/summary")
      .then((response) => response.ok)
      .catch(() => false);
    if (healthy) break;
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  const tests = spawn(
    process.execPath,
    ["node_modules/@playwright/test/cli.js", "test", ...process.argv.slice(2)],
    {
      cwd: web,
      stdio: "inherit",
      windowsHide: true,
      env: { ...process.env, STUDIO_TEST_PORT: port },
    },
  );
  const [code] = await once(tests, "exit");
  process.exitCode = code ?? 1;
} finally {
  if (server.exitCode === null) server.kill();
  await serverExit;
}
