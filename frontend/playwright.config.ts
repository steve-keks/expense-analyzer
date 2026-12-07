import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, devices } from "@playwright/test";

// Every run gets a fresh, throwaway database; the backend serves the built frontend.
const dataDir = mkdtempSync(join(tmpdir(), "cost-analyzer-e2e-"));
const port = 8765;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  reporter: "list",
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `uv run uvicorn app.main:app --host 127.0.0.1 --port ${port}`,
    cwd: "../backend",
    url: `http://127.0.0.1:${port}/api/health`,
    env: { COST_ANALYZER_DATA_DIR: dataDir, COST_ANALYZER_PORT: String(port) },
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
