import { defineConfig, devices } from "@playwright/test";

const python =
  process.platform === "win32" ? "../server/.venv/Scripts/python.exe" : "../server/.venv/bin/python";
const env = {
  VOICEE_ENGINES_DIR: "../server/tests/engines",
  VOICEE_WEB_DIR: "dist",
  PYTHONUTF8: "1",
  PYTHONUNBUFFERED: "1",
};
const server = (port: number, extra: Record<string, string> = {}) => ({
  command: `${python.replaceAll("/", process.platform === "win32" ? "\\" : "/")} -m voicee`,
  url: `http://127.0.0.1:${port}/health/ready`,
  env: { ...env, VOICEE_PORT: String(port), VOICEE_DATA_DIR: `test-results/data-${port}`, ...extra },
});

// These run the built app against the test engine, so no model or GPU is needed.
export default defineConfig({
  testDir: "tests",
  fullyParallel: true,
  workers: 4,
  timeout: 40_000,
  // Tests share one queue, so a job may wait for another test's job.
  expect: { timeout: 10_000 },
  reporter: "line",
  use: { baseURL: "http://127.0.0.1:8897", channel: "chrome", ...devices["Desktop Chrome"] },
  webServer: [server(8897), server(8898, { VOICEE_REQUIRE_API_KEY: "true" })],
});
