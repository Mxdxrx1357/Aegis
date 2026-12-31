import crypto from "node:crypto";
import { expect, test } from "@playwright/test";

const DEMO_EMAIL = "demo@aegis.test";
const DEMO_PASSWORD = "Vault-9-River-2026!";

function base32Decode(secret: string): Buffer {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const normalized = secret.trim().toUpperCase().replace(/=+$/, "");
  let bits = 0;
  let value = 0;
  const bytes: number[] = [];
  for (const char of normalized) {
    const index = alphabet.indexOf(char);
    if (index === -1) continue;
    value = (value << 5) | index;
    bits += 5;
    if (bits >= 8) {
      bytes.push((value >>> (bits - 8)) & 0xff);
      bits -= 8;
    }
  }
  return Buffer.from(bytes);
}

function totpCode(secret: string): string {
  const counter = Math.floor(Date.now() / 1000 / 30);
  const counterBuffer = Buffer.alloc(8);
  counterBuffer.writeBigUInt64BE(BigInt(counter));
  const digest = crypto
    .createHmac("sha1", base32Decode(secret))
    .update(counterBuffer)
    .digest();
  const offset = digest[digest.length - 1] & 0x0f;
  const code =
    ((digest[offset] & 0x7f) << 24) |
    (digest[offset + 1] << 16) |
    (digest[offset + 2] << 8) |
    digest[offset + 3];
  return String(code % 1000000).padStart(6, "0");
}

function localDateTimeInput(ms: number): string {
  const date = new Date(ms);
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

test.describe.configure({ mode: "serial" });

async function signUpNewUser(page: import("@playwright/test").Page) {
  const unique = `${Date.now()}-${Math.floor(Math.random() * 100000)}`;
  const email = `e2e-${unique}@aegis.test`;
  const password = `Vault-${unique.slice(-6)}-River!A9`;
  await page.goto("/");
  await page.getByRole("button", { name: "Create a new account" }).click();
  await page.getByLabel("Full name (optional)").fill("E2E Trader");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText(email)).toBeVisible({ timeout: 20000 });
  return { email, password };
}

async function signInDemo(page: import("@playwright/test").Page) {
  await page.goto("/");
  await page.getByLabel("Email").fill(DEMO_EMAIL);
  await page.getByLabel("Password").fill(DEMO_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText(DEMO_EMAIL)).toBeVisible({ timeout: 20000 });
}

test("signup and creating a strategy through the UI", async ({ page }) => {
  await signUpNewUser(page);

  const workspaceName = `E2E Desk ${Date.now()}`;
  await page.getByLabel("Workspace name").fill(workspaceName);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("option", { name: new RegExp(workspaceName) })).toBeAttached();

  const strategyName = `E2E Momentum ${Date.now()}`;
  await page.getByLabel("New strategy name").fill(strategyName);
  await page.getByLabel("Description (optional)").fill("Created by the browser test.");
  await page.getByRole("button", { name: "Create strategy" }).click();
  await expect(page.getByRole("button", { name: new RegExp(strategyName) })).toBeVisible();

  await page.getByRole("button", { name: "Create version" }).click();
  await expect(page.getByText("Version 1", { exact: true })).toBeVisible();
});

test("paper order, kill switch and equity history on the paper page", async ({ page }) => {
  await signInDemo(page);
  await page.goto("/paper");

  // The chart and the order ticket are on screen right away.
  await expect(page.locator("#chart-instrument")).toBeVisible();
  await expect(page.locator("#order-quantity")).toBeVisible();

  // Advanced settings live in the searchable Extra options drawer.
  await page.getByRole("button", { name: "Extra options" }).click();
  const drawer = page.getByRole("dialog", { name: "Extra options" });
  await expect(drawer).toBeVisible();
  await drawer.getByRole("button", { name: /Kill switches/ }).click();
  await expect(drawer.getByRole("heading", { name: "Automatic trading" })).toBeVisible();
  const pauseButton = drawer.getByRole("button", { name: "Pause all automatic links" });
  await expect(pauseButton).toBeVisible();
  await pauseButton.click();
  await expect(
    drawer.getByText("Kill switch is on. All automatic strategy links in this workspace are paused."),
  ).toBeVisible();
  await drawer.getByRole("button", { name: "Resume all automatic links" }).click();
  await expect(
    drawer.getByText(
      "Kill switch is off. Automatic strategy links can place orders when closed candles arrive from the real-time stream or catch-up.",
    ),
  ).toBeVisible();

  // Search jumps straight to a section: the new account form includes the
  // slippage field.
  await drawer.getByLabel("Search extra options").fill("new account");
  await expect(drawer.getByLabel("Slippage (bps)")).toBeVisible();
  await drawer.getByRole("button", { name: "Close extra options" }).click();
  await expect(drawer).toBeHidden();

  // Select the seeded demo account; the chart and the activity tabs appear.
  await page.getByRole("button", { name: /Paper Desk/ }).click();
  await expect(page.getByRole("tab", { name: /Positions/ })).toBeVisible();
  await expect(page.locator(".chart-panel canvas")).toBeVisible();

  // The equity history chart is in Extra options under Account details.
  await page.getByRole("button", { name: "Extra options" }).click();
  await page.getByLabel("Search extra options").fill("equity history");
  await expect(page.getByRole("heading", { name: "Equity history" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Equity history" })).toBeVisible();
  await page.getByRole("button", { name: "Close extra options" }).click();

  // Place a small order on the demo account and see it in the orders table.
  await page.locator("#order-quantity").fill("0.001");
  await page.getByRole("button", { name: /^Buy / }).click();
  await expect(page.getByRole("tab", { name: /Orders/ })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(
    page.locator("#panel-body").getByText("filled").first(),
  ).toBeVisible({
    timeout: 10000,
  });
});

test("viewing a completed backtest and its analysis metrics", async ({ page }) => {
  await signInDemo(page);
  await page.goto("/backtests");

  const runItem = page
    .getByRole("button", { name: /Momentum v\d+ on BTCUSDT.*completed/ })
    .first();
  await expect(runItem).toBeVisible({ timeout: 10000 });
  await runItem.click();

  await expect(page.getByText("Total return")).toBeVisible();
  await expect(page.getByText("Buy and hold")).toBeVisible();
  await expect(page.getByText("Win rate")).toBeVisible();
  await expect(page.getByText("Exposure")).toBeVisible();
  await expect(page.getByText("Turnover")).toBeVisible();
  await expect(page.getByRole("img", { name: "Equity curve" })).toBeVisible();
  await expect(page.getByText("Download trades CSV")).toBeVisible();
});

test("operations alert settings, deliveries, runner health and market quality", async ({ page }) => {
  await signInDemo(page);
  await page.goto("/operations");

  await expect(page.getByRole("heading", { name: "Alert settings" })).toBeVisible();
  const emailEnabled = page.getByLabel("Email alerts enabled");
  await expect(emailEnabled).toBeVisible();
  if (!(await emailEnabled.isChecked())) {
    await emailEnabled.check();
  }
  await page.getByLabel("Quiet hours start (UTC)").fill("22:00");
  await page.getByLabel("Quiet hours end (UTC)").fill("23:00");
  await page.getByLabel("Email minimum severity").selectOption("warning");
  await page.getByLabel("Webhook minimum severity").selectOption("critical");
  await page.getByRole("button", { name: "Save alert settings" }).click();
  await expect(page.getByText("Alert settings saved.")).toBeVisible({
    timeout: 10000,
  });

  await page.getByRole("button", { name: "Send test alert" }).click();
  await expect(page.getByText("Test alert sent.")).toBeVisible({
    timeout: 10000,
  });

  await expect(page.getByRole("heading", { name: "Alert deliveries" })).toBeVisible();
  await page.getByLabel("Delivery filter").selectOption("all");
  await expect(
    page.getByText("Test alert from workspace settings.").first(),
  ).toBeVisible({ timeout: 10000 });
  await expect(page.getByRole("heading", { name: "Runner health" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Market data quality" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "CRYPTO" })).toBeVisible();
});

test("paper portfolio limits, exposures, link performance and account pause", async ({
  page,
}) => {
  test.setTimeout(60000);
  await signInDemo(page);
  await page.goto("/paper");
  await page.getByRole("button", { name: /Paper Desk/ }).click();
  await expect(page.getByRole("tab", { name: /Positions/ })).toBeVisible();

  // Every advanced panel lives in the Extra options drawer and is found by
  // searching for it.
  const openExtra = async (query: string) => {
    await page.getByRole("button", { name: "Extra options" }).click();
    const drawer = page.getByRole("dialog", { name: "Extra options" });
    await drawer.getByLabel("Search extra options").fill(query);
    return drawer;
  };

  let drawer = await openExtra("portfolio limits");
  await expect(
    drawer.getByRole("heading", { name: "Portfolio limits and exposures" }),
  ).toBeVisible();
  await drawer.getByLabel("Max gross exposure").fill("100000");
  await drawer.getByRole("button", { name: "Save portfolio limits" }).click();
  await expect(drawer.getByText("Portfolio limits saved.")).toBeVisible({
    timeout: 10000,
  });
  await expect(drawer.getByText("Gross exposure", { exact: true })).toBeVisible();
  await expect(drawer.getByText("Net exposure", { exact: true })).toBeVisible();
  await drawer.getByRole("button", { name: "Close extra options" }).click();

  drawer = await openExtra("link performance");
  await expect(drawer.getByRole("heading", { name: "Link performance" })).toBeVisible();
  await expect(drawer.getByText("Fees").first()).toBeVisible({ timeout: 10000 });
  await expect(drawer.getByText("Slippage cost").first()).toBeVisible();
  await expect(drawer.getByText("Max drawdown").first()).toBeVisible();
  await drawer.getByRole("button", { name: "Close extra options" }).click();

  drawer = await openExtra("kill switch");
  await expect(
    drawer.getByRole("heading", { name: "Account kill switch" }),
  ).toBeVisible();
  await expect(drawer.getByRole("button", { name: "Pause account" })).toBeVisible();
  await drawer.getByRole("button", { name: "Pause account" }).click();
  await expect(drawer.getByText("Account kill switch is on.")).toBeVisible({
    timeout: 10000,
  });
  await drawer.getByRole("button", { name: "Resume account" }).click();
  await expect(drawer.getByRole("button", { name: "Pause account" })).toBeVisible({
    timeout: 10000,
  });
  await drawer.getByRole("button", { name: "Close extra options" }).click();
});

test("account security: enable 2FA, sign in with a code and disable 2FA", async ({
  page,
}) => {
  const { email, password } = await signUpNewUser(page);
  await page.goto("/operations");
  await expect(page.getByRole("heading", { name: "Account security" })).toBeVisible();

  await page.getByRole("button", { name: "Start 2FA setup" }).click();
  const secret = (await page.getByTestId("totp-secret").textContent())?.trim() ?? "";
  expect(secret.length).toBeGreaterThan(0);
  await expect(page.getByTestId("totp-uri")).toContainText("otpauth://totp/");

  await page.getByLabel("Authentication code").fill(totpCode(secret));
  await page.getByRole("button", { name: "Confirm and enable 2FA" }).click();
  await expect(
    page.getByText("Two-factor login is enabled. Save your recovery codes now."),
  ).toBeVisible({ timeout: 10000 });
  const recoveryCodes = page.getByTestId("recovery-codes").locator("code");
  await expect(recoveryCodes).toHaveCount(8);
  const recoveryCode = (await recoveryCodes.first().textContent())?.trim() ?? "";

  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Two-factor login" })).toBeVisible();
  await page.getByLabel("Authentication code").fill(recoveryCode);
  await page.getByRole("button", { name: "Verify and sign in" }).click();
  await expect(page.getByText(email)).toBeVisible({ timeout: 20000 });

  await page.goto("/operations");
  await expect(page.getByRole("heading", { name: "Account security" })).toBeVisible();
  await page.locator("#security-password").fill(password);
  await page.getByRole("button", { name: "Disable 2FA" }).click();
  await expect(page.getByText("Two-factor login is disabled.")).toBeVisible({
    timeout: 10000,
  });
  await expect(page.getByRole("button", { name: "Start 2FA setup" })).toBeVisible();
});

test("operations service health, alert actions, incidents, tokens and reports", async ({
  page,
}) => {
  test.setTimeout(60000);
  await signInDemo(page);
  await page.goto("/operations");

  await expect(page.getByRole("heading", { name: "Service health" })).toBeVisible();
  await expect(page.getByText("Overall status:")).toBeVisible({ timeout: 10000 });
  await expect(page.getByRole("heading", { name: "Alert actions" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Market data incidents" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "API tokens" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Scheduled reports" })).toBeVisible();

  const tokenName = `E2E Token ${Date.now()}`;
  await page.getByLabel("Token name").fill(tokenName);
  await page.getByRole("button", { name: "Create token" }).click();
  await expect(page.getByText(/Copy this token now/)).toBeVisible({ timeout: 10000 });
  const tokenRow = page.locator("tr", { hasText: tokenName });
  await expect(tokenRow.getByText("Active")).toBeVisible();
  await tokenRow.getByRole("button", { name: "Revoke" }).click();
  await expect(tokenRow.getByText("Revoked")).toBeVisible({ timeout: 10000 });

  const reportName = `E2E Report ${Date.now()}`;
  await page.getByLabel("Report name").fill(reportName);
  await page.getByLabel("Report frequency").selectOption("daily");
  await page.getByLabel("Report recipients (comma separated)").fill(DEMO_EMAIL);
  await page.getByRole("button", { name: "Add scheduled report" }).click();
  await expect(page.getByText("Scheduled report saved.")).toBeVisible({ timeout: 10000 });
  await expect(page.locator("tr", { hasText: reportName })).toBeVisible();
});

test("paper account controls: execution, cash, clone, archive, reset and bulk", async ({
  page,
}) => {
  test.setTimeout(60000);
  await signInDemo(page);
  await page.goto("/paper");
  await page.getByRole("button", { name: /Paper Desk/ }).click();
  await expect(page.getByRole("tab", { name: /Positions/ })).toBeVisible();

  // Account tools are in Extra options; search for "account tools".
  await page.getByRole("button", { name: "Extra options" }).click();
  const drawer = page.getByRole("dialog", { name: "Extra options" });
  await drawer.getByLabel("Search extra options").fill("account tools");

  await expect(drawer.getByRole("heading", { name: "Account controls" })).toBeVisible();
  await expect(drawer.getByRole("heading", { name: "Backtest drift" })).toBeVisible();
  await expect(drawer.getByRole("heading", { name: "Incident timeline" })).toBeVisible();

  await page.getByLabel("Spread (bps)").fill("2");
  await page.getByLabel("Fill delay (seconds)").fill("0");
  await page.getByLabel("Volume limit (% of candle)").fill("100");
  await page.getByRole("button", { name: "Save execution settings" }).click();
  await expect(page.getByText("Execution settings saved.")).toBeVisible({ timeout: 10000 });

  await page.getByLabel("Cash amount").fill("50");
  await page.getByLabel("Cash reason").fill("E2E top up");
  await page.getByRole("button", { name: "Adjust cash" }).click();
  await expect(page.getByText("Cash adjusted.")).toBeVisible({ timeout: 10000 });

  const cloneName = `E2E Clone ${Date.now()}`;
  await page.getByLabel("Clone account name (optional)").fill(cloneName);
  await page.getByRole("button", { name: "Clone account" }).click();
  await expect(page.getByText("Account cloned.")).toBeVisible({ timeout: 10000 });
  await expect(page.getByRole("button", { name: new RegExp(cloneName) })).toBeVisible();

  await page.getByRole("button", { name: "Archive account" }).click();
  await expect(page.getByText("Account archived.")).toBeVisible({ timeout: 10000 });
  await page.getByRole("button", { name: "Restore account" }).click();
  await expect(page.getByText("Account restored.")).toBeVisible({ timeout: 10000 });
  await page.getByRole("button", { name: "Reset account" }).click();
  await expect(page.getByText("Account reset.")).toBeVisible({ timeout: 10000 });

  await page.getByRole("button", { name: "Pause all accounts and links" }).click();
  await expect(page.getByText("All accounts and links paused.")).toBeVisible({ timeout: 10000 });
  await page.getByRole("button", { name: "Resume all accounts and links" }).click();
  await expect(page.getByText("All accounts and links resumed.")).toBeVisible({ timeout: 10000 });
});

test("members panel invites, resends and revokes a pending member", async ({
  page,
}) => {
  await signInDemo(page);
  await page.goto("/operations");
  const members = page.locator("section.card", {
    has: page.getByRole("heading", { name: "Members", exact: true }),
  });
  await expect(members).toBeVisible({ timeout: 10000 });
  await expect(
    members.getByRole("combobox", { name: "Role for demo@aegis.test" }),
  ).toHaveValue("owner");

  const email = `e2e-invite-${Date.now()}@aegis.test`;
  await members.locator("#invite-email").fill(email);
  await members.locator("#invite-role").selectOption("viewer");
  await members.getByRole("button", { name: "Send invitation" }).click();
  await expect(page.getByText("Invitation sent.", { exact: true })).toBeVisible({
    timeout: 10000,
  });
  const row = members.locator("tr", { hasText: email });
  await expect(row).toBeVisible();
  await expect(row.getByText("Viewer")).toBeVisible();

  await row.getByRole("button", { name: "Resend" }).click();
  await expect(page.getByText("Invitation sent again.")).toBeVisible({
    timeout: 10000,
  });
  const refreshedRow = members.locator("tr", { hasText: email });
  await refreshedRow.getByRole("button", { name: "Revoke" }).click();
  await expect(page.getByText("Invitation revoked.")).toBeVisible({
    timeout: 10000,
  });
  await expect(members.locator("tr", { hasText: email })).toHaveCount(0);
});

test("account security: change password keeps the session and new password signs in", async ({
  page,
}) => {
  test.setTimeout(60000);
  const { email, password } = await signUpNewUser(page);
  const newPassword = `New-Pass-${Date.now()}-Strong!9`;
  await page.goto("/operations");
  await expect(
    page.getByRole("heading", { name: "Change password", exact: true }),
  ).toBeVisible();

  await page.locator("#change-current-password").fill(password);
  await page.locator("#change-new-password").fill(newPassword);
  await page.locator("#change-confirm-password").fill("Mismatch-Pass-2026!");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("The new passwords do not match.")).toBeVisible();

  await page.locator("#change-current-password").fill("Wrong-Current-2026!");
  await page.locator("#change-confirm-password").fill(newPassword);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText(/Current password is not correct/)).toBeVisible({
    timeout: 10000,
  });

  await page.locator("#change-current-password").fill(password);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(
    page.getByText("Password changed. Your session stays signed in."),
  ).toBeVisible({ timeout: 10000 });
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(newPassword);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText(email)).toBeVisible({ timeout: 20000 });
});

test("accept-invite page explains a missing token", async ({ page }) => {
  await page.goto("/accept-invite");
  await expect(
    page.getByText("This invitation link has no token."),
  ).toBeVisible();
});

test("parameter sweep, walk-forward and portfolio backtests", async ({ page }) => {
  test.setTimeout(60000);
  await signInDemo(page);
  await page.goto("/backtests");

  await expect(page.getByRole("heading", { name: "Sweeps and walk-forward" })).toBeVisible({
    timeout: 10000,
  });
  await expect(page.getByRole("heading", { name: "Portfolio backtest" })).toBeVisible();

  // Use the seeded completed run's IDs and dates so candles always exist.
  const workspaces = await (await page.request.get("/api/v1/workspaces/")).json();
  const runs = await (
    await page.request.get(`/api/v1/workspaces/${workspaces[0].id}/backtests/`)
  ).json();
  const seedRun = runs.find((item: { status: string }) => item.status === "completed");
  expect(seedRun).toBeTruthy();
  await page.locator("#bt-strategy").selectOption(seedRun.strategy_id);
  await page.locator("#bt-version").selectOption(seedRun.version_id);
  await page.locator("#bt-instrument").selectOption(seedRun.instrument_id);
  await page.locator("#bt-timeframe").selectOption(seedRun.timeframe);
  await page.locator("#bt-start").fill(localDateTimeInput(Date.parse(seedRun.start)));
  await page.locator("#bt-end").fill(localDateTimeInput(Date.parse(seedRun.end)));
  await page.locator("#parameter-grid").fill('{"fast": [5, 10]}');
  await page.locator("#train-bars").fill("10");
  await page.locator("#test-bars").fill("10");

  await page.getByRole("button", { name: "Run parameter sweep" }).click();
  await expect(page.getByText("Parameter sweep queued.")).toBeVisible({ timeout: 10000 });
  await expect(page.getByRole("cell", { name: "sweep" }).last()).toBeVisible();

  await page.getByRole("button", { name: "Run walk-forward" }).click();
  await expect(page.getByText("Walk-forward study queued.")).toBeVisible({ timeout: 10000 });
  await expect(page.getByRole("cell", { name: "walkforward" }).last()).toBeVisible();

  const versionId = seedRun.version_id;
  const instrumentId = seedRun.instrument_id;
  const now = Date.now();
  const portfolioName = `E2E Portfolio ${now}`;
  await page.getByLabel("Portfolio name").fill(portfolioName);
  await page
    .getByLabel("Portfolio legs (JSON array)")
    .fill(
      JSON.stringify([
        { version_id: versionId, instrument_id: instrumentId, weight: "1" },
        { version_id: versionId, instrument_id: instrumentId, weight: "1" },
      ]),
    );
  await page.getByRole("button", { name: "Run portfolio backtest" }).click();
  await expect(page.getByText("Portfolio backtest queued.")).toBeVisible({ timeout: 10000 });
  await expect(page.locator("tr", { hasText: portfolioName })).toBeVisible();
});
