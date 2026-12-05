// Starts the real API process, serving the built web app, for the browser tests.
// Production settings (so the real security headers apply) with a throwaway database and the
// one-click demo farmer switched on. Nothing here touches your own data.
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const dist = path.join(root, "dist");
if (!existsSync(path.join(dist, "index.html"))) {
  console.error("dist/ is missing. Run `npm run build` first, then `npm run e2e`.");
  process.exit(1);
}

const port = process.env.E2E_PORT ?? "8123";
const work = mkdtempSync(path.join(tmpdir(), "ankur-e2e-"));
const posix = (p) => p.split(path.sep).join("/");

const child = spawn(
  process.env.E2E_PYTHON ?? "python",
  ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", port, "--log-level", "warning"],
  {
    cwd: path.join(root, "backend"),
    stdio: "inherit",
    env: {
      ...process.env,
      ENVIRONMENT: "production",
      SECRET_KEY: "e2e-only-signing-key-0123456789-abcdefghijklmnopqrstuvwxyz",
      DATABASE_URL: `sqlite:///${posix(path.join(work, "e2e.db"))}`,
      UPLOAD_DIR: path.join(work, "uploads"),
      FRONTEND_DIST: dist,
      DEMO_LOGIN_ENABLED: "true",
      // A leftover .env from development must not change what the tests run against.
      ADMIN_EMAIL: "",
      ADMIN_PASSWORD: "",
      LOVABLE_API_KEY: "",
    },
  },
);

function cleanup() {
  try {
    rmSync(work, { recursive: true, force: true });
  } catch {
    /* the OS clears the temp folder eventually */
  }
}

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => {
    child.kill();
  });
}
child.on("exit", (code) => {
  cleanup();
  process.exit(code ?? 0);
});
child.on("error", (err) => {
  console.error(`Could not start the API (${err.message}). Install the backend requirements first.`);
  cleanup();
  process.exit(1);
});
