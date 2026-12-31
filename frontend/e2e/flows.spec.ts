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

// The local dev server compiles pages on first visit and can be slow, so give
// every flow enough room to finish instead of failing on the default 30s.
test.beforeEach(() => {
  test.setTimeout(120000);
});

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
  // Sessions are bound to the browser's device details on the server. A rare
  // dev-server race can drop the cookie right after login, so confirm the
  // session still answers before handing the page to the test, and sign in
  // again if it does not.
  for (let attempt = 0; attempt < 3; attempt += 1) {
    await page.goto("/");
    await page.getByLabel("Email").fill(DEMO_EMAIL);
    await page.getByLabel("Password").fill(DEMO_PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByText(DEMO_EMAIL)).toBeVisible({ timeout: 20000 });
    const alive = await page.evaluate(async () => {
      const response = await fetch("/api/v1/auth/me/", { credentials: "include" });
      return response.status === 200;
    });
    if (alive) return;
  }
}

async function openExtra(page: import("@playwright/test").Page) {
  const dialog = page.getByRole("dialog", { name: "Extra options" });
  if (!(await dialog.isVisible().catch(() => false))) {
    await page.getByRole("button", { name: "Extra options" }).click();
  }
  await expect(dialog).toBeVisible();
  return dialog;
}

async function chooseExtraSection(
  dialog: import("@playwright/test").Locator,
  title: string,
) {
  const back = dialog.getByRole("button", { name: /All extra options/ });
  if (await back.isVisible().catch(() => false)) {
    await back.click();
  }
  await dialog.locator(".extra-item", { hasText: title }).first().click();
  await expect(
    dialog.getByRole("heading", { name: title, exact: true }).first(),
  ).toBeVisible();
}

async function closeExtra(page: import("@playwright/test").Page) {
  const dialog = page.getByRole("dialog", { name: "Extra options" });
  if (await dialog.isVisible().catch(() => false)) {
    await dialog.getByRole("button", { name: "Close extra options" }).click();
    await expect(dialog).toHaveCount(0);
  }
}

test("signup and creating a strategy through the UI", async ({ page }) => {
  test.setTimeout(90000);
  await signUpNewUser(page);

  const workspaceName = `E2E Desk ${Date.now()}`;
  await page.getByLabel("Workspace name").fill(workspaceName);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("option", { name: new RegExp(workspaceName) })).toBeAttached();

  const strategyName = `E2E Momentum ${Date.now()}`;
  await page.getByRole("button", { name: "+ New strategy" }).click();
  const drawer = await openExtra(page);
  await expect(drawer.getByRole("heading", { name: "New strategy" })).toBeVisible();
  await drawer.getByLabel("New strategy name").fill(strategyName);
  await drawer.getByLabel("Description (optional)").fill("Created by the browser test.");
  await drawer.getByRole("button", { name: "Create strategy" }).click();
  await expect(drawer.getByLabel("New strategy name")).toHaveValue("");
  await closeExtra(page);
  await expect(page.getByRole("button", { name: new RegExp(strategyName) })).toBeVisible();

  await page.getByRole("button", { name: "+ New version" }).click();
  const versionDrawer = await openExtra(page);
  await expect(versionDrawer.getByRole("heading", { name: "New version" })).toBeVisible();
  await versionDrawer.getByRole("button", { name: "Create version" }).click();
  await closeExtra(page);
  await expect(page.getByText("Version 1", { exact: true })).toBeVisible();
});

test("paper order, kill switch and equity history on the paper page", async ({ page }) => {
  test.setTimeout(180000);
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
  const resumeButton = drawer.getByRole("button", { name: "Resume all automatic links" });
  const killedText =
    "Kill switch is on. All automatic strategy links in this workspace are paused.";
  const runningText =
    "Kill switch is off. Automatic strategy links can place orders when closed candles arrive from the real-time stream or catch-up.";
  // An interrupted earlier run can leave the workspace paused; start from off.
  if (await resumeButton.isVisible().catch(() => false)) {
    await resumeButton.click();
    await expect(drawer.getByText(runningText)).toBeVisible({ timeout: 15000 });
  }
  await expect(pauseButton).toBeVisible({ timeout: 15000 });
  await pauseButton.click();
  await expect(drawer.getByText(killedText)).toBeVisible({ timeout: 15000 });
  await resumeButton.click();
  await expect(drawer.getByText(runningText)).toBeVisible({ timeout: 15000 });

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

  // The equity history chart is in Extra options under Account details. An
  // account with no daily snapshots yet shows a short empty state instead.
  await page.getByRole("button", { name: "Extra options" }).click();
  await page.getByLabel("Search extra options").fill("equity history");
  await expect(page.getByRole("heading", { name: "Equity history" })).toBeVisible();
  await expect(
    page
      .getByRole("img", { name: "Equity history" })
      .or(page.getByText("No equity history yet.")),
  ).toBeVisible({ timeout: 30000 });
  await page.getByRole("button", { name: "Close extra options" }).click();

  // Place a small order on the demo account and see it in the orders table.
  await page.locator("#order-quantity").fill("0.001");
  await page.getByRole("button", { name: /^Buy / }).click();
  await expect(page.getByRole("tab", { name: /Orders/ })).toHaveAttribute(
    "aria-selected",
    "true",
    { timeout: 30000 },
  );
  await expect(
    page.locator("#panel-body").getByText("filled").first(),
  ).toBeVisible({
    timeout: 30000,
  });
});

test("viewing a completed backtest and its analysis metrics", async ({ page }) => {
  await signInDemo(page);
  await page.goto("/backtests");

  const runItem = page
    .getByRole("button", { name: /Momentum v\d+ on BTCUSDT.*completed/ })
    .first();
  await expect(runItem).toBeVisible({ timeout: 30000 });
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

  const drawer = await openExtra(page);
  await chooseExtraSection(drawer, "Alert settings");
  const emailEnabled = drawer.getByLabel("Email alerts enabled");
  await expect(emailEnabled).toBeVisible();
  if (!(await emailEnabled.isChecked())) {
    await emailEnabled.check();
  }
  await drawer.getByLabel("Quiet hours start (UTC)").fill("22:00");
  await drawer.getByLabel("Quiet hours end (UTC)").fill("23:00");
  await drawer.getByLabel("Email minimum severity").selectOption("warning");
  await drawer.getByLabel("Webhook minimum severity").selectOption("critical");
  await drawer.getByRole("button", { name: "Save alert settings" }).click();
  await expect(drawer.getByText("Alert settings saved.")).toBeVisible({
    timeout: 30000,
  });

  await drawer.getByRole("button", { name: "Send test alert" }).click();
  await expect(drawer.getByText("Test alert sent.")).toBeVisible({
    timeout: 30000,
  });

  await chooseExtraSection(drawer, "Alert deliveries");
  await expect(drawer.getByRole("heading", { name: "Alert deliveries" })).toBeVisible();
  await drawer.getByLabel("Delivery filter").selectOption("all");
  await expect(
    drawer.getByText("Test alert from workspace settings.").first(),
  ).toBeVisible({ timeout: 30000 });
  await chooseExtraSection(drawer, "Runner health");
  await chooseExtraSection(drawer, "Market data quality");
  await expect(drawer.getByRole("cell", { name: "CRYPTO" })).toBeVisible();
});

test("paper portfolio limits, exposures, link performance and account pause", async ({
  page,
}) => {
  test.setTimeout(180000);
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
    timeout: 30000,
  });
  await expect(drawer.getByText("Gross exposure", { exact: true })).toBeVisible();
  await expect(drawer.getByText("Net exposure", { exact: true })).toBeVisible();
  await drawer.getByRole("button", { name: "Close extra options" }).click();

  drawer = await openExtra("link performance");
  await expect(drawer.getByRole("heading", { name: "Link performance" })).toBeVisible();
  await expect(drawer.getByText("Fees").first()).toBeVisible({ timeout: 30000 });
  await expect(drawer.getByText("Slippage cost").first()).toBeVisible();
  await expect(drawer.getByText("Max drawdown").first()).toBeVisible();
  await drawer.getByRole("button", { name: "Close extra options" }).click();

  drawer = await openExtra("kill switch");
  await expect(
    drawer.getByRole("heading", { name: "Account kill switch" }),
  ).toBeVisible();
  const resumeAccount = drawer.getByRole("button", { name: "Resume account" });
  const pauseAccount = drawer.getByRole("button", { name: "Pause account" });
  const settle = async (button: import("@playwright/test").Locator) =>
    button
      .waitFor({ state: "visible", timeout: 12000 })
      .then(() => true)
      .catch(() => false);

  // An interrupted earlier run can leave the account paused; start from active.
  for (
    let attempt = 0;
    attempt < 4 && !(await pauseAccount.isVisible().catch(() => false));
    attempt += 1
  ) {
    if (await resumeAccount.isVisible().catch(() => false)) {
      await resumeAccount.click();
    }
    await settle(pauseAccount);
  }

  // A late account snapshot can briefly restore the previous button, so click
  // again until the saved state sticks.
  let paused = false;
  for (let attempt = 0; attempt < 4 && !paused; attempt += 1) {
    if (await pauseAccount.isVisible().catch(() => false)) {
      await pauseAccount.click();
    }
    paused = await settle(resumeAccount);
  }
  expect(paused, "account shows Resume account after pausing").toBe(true);
  await expect(drawer.getByText("Account kill switch is on.")).toBeVisible({
    timeout: 30000,
  });

  let resumed = false;
  for (let attempt = 0; attempt < 4 && !resumed; attempt += 1) {
    if (await resumeAccount.isVisible().catch(() => false)) {
      await resumeAccount.click();
    }
    resumed = await settle(pauseAccount);
  }
  expect(resumed, "account shows Pause account after resuming").toBe(true);
  await drawer.getByRole("button", { name: "Close extra options" }).click();
});

test("account security: enable 2FA, sign in with a code and disable 2FA", async ({
  page,
}) => {
  const { email, password } = await signUpNewUser(page);
  await page.goto("/operations");
  let drawer = await openExtra(page);
  await chooseExtraSection(drawer, "Account security");
  await expect(drawer.getByRole("heading", { name: "Account security" })).toBeVisible();

  await drawer.getByRole("button", { name: "Start 2FA setup" }).click();
  const secret = (await drawer.getByTestId("totp-secret").textContent())?.trim() ?? "";
  expect(secret.length).toBeGreaterThan(0);
  await expect(drawer.getByTestId("totp-uri")).toContainText("otpauth://totp/");

  await drawer.getByLabel("Authentication code").fill(totpCode(secret));
  await drawer.getByRole("button", { name: "Confirm and enable 2FA" }).click();
  await expect(
    drawer.getByText("Two-factor login is enabled. Save your recovery codes now."),
  ).toBeVisible({ timeout: 30000 });
  const recoveryCodes = drawer.getByTestId("recovery-codes").locator("code");
  await expect(recoveryCodes).toHaveCount(8);
  const recoveryCode = (await recoveryCodes.first().textContent())?.trim() ?? "";

  await closeExtra(page);
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Two-factor login" })).toBeVisible({
    timeout: 20000,
  });
  await page.getByLabel("Authentication code").fill(recoveryCode);
  await page.getByRole("button", { name: "Verify and sign in" }).click();
  await expect(page.getByText(email)).toBeVisible({ timeout: 20000 });

  await page.goto("/operations");
  drawer = await openExtra(page);
  await chooseExtraSection(drawer, "Account security");
  await expect(drawer.getByRole("heading", { name: "Account security" })).toBeVisible();
  await drawer.locator("#security-password").fill(password);
  await drawer.getByRole("button", { name: "Disable 2FA" }).click();
  await expect(drawer.getByText("Two-factor login is disabled.")).toBeVisible({
    timeout: 30000,
  });
  await expect(drawer.getByRole("button", { name: "Start 2FA setup" })).toBeVisible();
});

test("operations service health, alert actions, incidents, tokens and reports", async ({
  page,
}) => {
  test.setTimeout(180000);
  await signInDemo(page);
  await page.goto("/operations");

  const drawer = await openExtra(page);
  await chooseExtraSection(drawer, "Service health");
  await expect(drawer.getByText("Overall status:")).toBeVisible({ timeout: 30000 });
  await chooseExtraSection(drawer, "Alert actions");
  await chooseExtraSection(drawer, "Market data incidents");
  await chooseExtraSection(drawer, "API tokens");

  const tokenName = `E2E Token ${Date.now()}`;
  await drawer.getByLabel("Token name").fill(tokenName);
  await drawer.getByRole("button", { name: "Create token" }).click();
  await expect(drawer.getByText(/Copy this token now/)).toBeVisible({ timeout: 30000 });
  const tokenRow = drawer.locator("tr", { hasText: tokenName });
  await expect(tokenRow.getByText("Active")).toBeVisible();
  await tokenRow.getByRole("button", { name: "Revoke" }).click();
  await expect(tokenRow.getByText("Revoked")).toBeVisible({ timeout: 30000 });

  await chooseExtraSection(drawer, "Scheduled reports");
  const reportName = `E2E Report ${Date.now()}`;
  await drawer.getByLabel("Report name").fill(reportName);
  await drawer.getByLabel("Report frequency").selectOption("daily");
  await drawer.getByLabel("Report recipients (comma separated)").fill(DEMO_EMAIL);
  await drawer.getByRole("button", { name: "Add scheduled report" }).click();
  await expect(drawer.getByText("Scheduled report saved.")).toBeVisible({ timeout: 30000 });
  await expect(drawer.locator("tr", { hasText: reportName })).toBeVisible();
});

test("paper account controls: execution, cash, clone, archive, reset and bulk", async ({
  page,
}) => {
  test.setTimeout(180000);
  await signInDemo(page);
  await page.goto("/paper");
  await page.getByRole("button", { name: /Paper Desk/ }).click();
  await expect(page.getByRole("tab", { name: /Positions/ })).toBeVisible();

  // Account tools are in Extra options; search for "account tools".
  await page.getByRole("button", { name: "Extra options" }).click();
  const drawer = page.getByRole("dialog", { name: "Extra options" });
  await drawer.getByLabel("Search extra options").fill("account tools");

  await expect(drawer.getByRole("heading", { name: "Account controls" })).toBeVisible({
    timeout: 30000,
  });
  await expect(drawer.getByRole("heading", { name: "Backtest drift" })).toBeVisible();
  await expect(drawer.getByRole("heading", { name: "Incident timeline" })).toBeVisible();

  await page.getByLabel("Spread (bps)").fill("2");
  await page.getByLabel("Fill delay (seconds)").fill("0");
  await page.getByLabel("Volume limit (% of candle)").fill("100");
  await page.getByRole("button", { name: "Save execution settings" }).click();
  await expect(page.getByText("Execution settings saved.")).toBeVisible({ timeout: 30000 });

  await page.getByLabel("Cash amount").fill("50");
  await page.getByLabel("Cash reason").fill("E2E top up");
  await page.getByRole("button", { name: "Adjust cash" }).click();
  await expect(page.getByText("Cash adjusted.")).toBeVisible({ timeout: 30000 });

  const cloneName = `E2E Clone ${Date.now()}`;
  await page.getByLabel("Clone account name (optional)").fill(cloneName);
  await page.getByRole("button", { name: "Clone account" }).click();
  await expect(page.getByText("Account cloned.")).toBeVisible({ timeout: 30000 });
  await expect(page.getByRole("button", { name: new RegExp(cloneName) })).toBeVisible();

  // Switch to the fresh clone so archiving, restoring and resetting never touch
  // the seeded demo account or its history. The drawer is modal, so close it
  // while picking the clone from the account list, then reopen it.
  await page.getByRole("button", { name: "Close extra options" }).click();
  await page.getByRole("button", { name: new RegExp(cloneName) }).click();
  await page.getByRole("button", { name: "Extra options" }).click();
  await drawer.getByLabel("Search extra options").fill("account tools");
  await expect(drawer.getByRole("heading", { name: "Account controls" })).toBeVisible({
    timeout: 30000,
  });
  await expect(drawer.getByText(cloneName)).toBeVisible({ timeout: 30000 });
  await expect(drawer.getByRole("button", { name: "Archive account" })).toBeVisible({
    timeout: 30000,
  });
  await page.getByRole("button", { name: "Archive account" }).click();
  await expect(page.getByText("Account archived.")).toBeVisible({ timeout: 30000 });
  await page.getByRole("button", { name: "Restore account" }).click();
  await expect(page.getByText("Account restored.")).toBeVisible({ timeout: 30000 });
  await page.getByRole("button", { name: "Reset account" }).click();
  await expect(page.getByText("Account reset.")).toBeVisible({ timeout: 30000 });

  await page.getByRole("button", { name: "Pause all accounts and links" }).click();
  await expect(page.getByText("All accounts and links paused.")).toBeVisible({ timeout: 30000 });
  await page.getByRole("button", { name: "Resume all accounts and links" }).click();
  await expect(page.getByText("All accounts and links resumed.")).toBeVisible({ timeout: 30000 });
});

test("members panel invites, resends and revokes a pending member", async ({
  page,
}) => {
  await signInDemo(page);
  await page.goto("/operations");
  const drawer = await openExtra(page);
  await chooseExtraSection(drawer, "Members");
  const members = drawer.locator("section.card", {
    has: page.getByRole("heading", { name: "Members", exact: true }),
  });
  await expect(members).toBeVisible({ timeout: 30000 });
  await expect(
    members.getByRole("combobox", { name: "Role for demo@aegis.test" }),
  ).toHaveValue("owner");

  const email = `e2e-invite-${Date.now()}@aegis.test`;
  await members.locator("#invite-email").fill(email);
  await members.locator("#invite-role").selectOption("viewer");
  await members.getByRole("button", { name: "Send invitation" }).click();
  await expect(page.getByText("Invitation sent.", { exact: true })).toBeVisible({
    timeout: 30000,
  });
  const row = members.locator("tr", { hasText: email });
  await expect(row).toBeVisible();
  await expect(row.getByText("Viewer")).toBeVisible();

  await row.getByRole("button", { name: "Resend" }).click();
  await expect(page.getByText("Invitation sent again.")).toBeVisible({
    timeout: 30000,
  });
  const refreshedRow = members.locator("tr", { hasText: email });
  await refreshedRow.getByRole("button", { name: "Revoke" }).click();
  await expect(page.getByText("Invitation revoked.")).toBeVisible({
    timeout: 30000,
  });
  await expect(members.locator("tr", { hasText: email })).toHaveCount(0);
});

test("account security: change password keeps the session and new password signs in", async ({
  page,
}) => {
  test.setTimeout(180000);
  const { email, password } = await signUpNewUser(page);
  const newPassword = `New-Pass-${Date.now()}-Strong!9`;
  await page.goto("/operations");
  const drawer = await openExtra(page);
  await chooseExtraSection(drawer, "Account security");
  await expect(
    drawer.getByRole("heading", { name: "Change password", exact: true }),
  ).toBeVisible();

  await drawer.locator("#change-current-password").fill(password);
  await drawer.locator("#change-new-password").fill(newPassword);
  await drawer.locator("#change-confirm-password").fill("Mismatch-Pass-2026!");
  await drawer.getByRole("button", { name: "Change password" }).click();
  await expect(drawer.getByText("The new passwords do not match.")).toBeVisible();

  await drawer.locator("#change-current-password").fill("Wrong-Current-2026!");
  await drawer.locator("#change-confirm-password").fill(newPassword);
  await drawer.getByRole("button", { name: "Change password" }).click();
  await expect(drawer.getByText(/Current password is not correct/)).toBeVisible({
    timeout: 30000,
  });

  await drawer.locator("#change-current-password").fill(password);
  await drawer.getByRole("button", { name: "Change password" }).click();
  await expect(
    drawer.getByText("Password changed. Your session stays signed in."),
  ).toBeVisible({ timeout: 30000 });
  await closeExtra(page);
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
  test.setTimeout(420000);
  await signInDemo(page);
  await page.goto("/backtests");

  // Use a completed run's IDs and dates so candles always exist. The API lists
  // newest runs first, and earlier sweep/walk-forward runs only cover short
  // windows, so pick the completed run that spans the most candles.
  const timeframeMs: Record<string, number> = {
    "5m": 5 * 60000,
    "15m": 15 * 60000,
    "1h": 60 * 60000,
    "4h": 4 * 60 * 60000,
    "1d": 24 * 60 * 60000,
  };
  const barsOf = (run: { timeframe: string; start: string; end: string }) =>
    Math.floor(
      (Date.parse(run.end) - Date.parse(run.start)) /
        (timeframeMs[run.timeframe] ?? 60 * 60000),
    ) + 1;
  const workspaces = await (await page.request.get("/api/v1/workspaces/")).json();
  const runs = await (
    await page.request.get(`/api/v1/workspaces/${workspaces[0].id}/backtests/`)
  ).json();
  const seedRun = runs
    .filter((item: { status: string }) => item.status === "completed")
    .sort(
      (a: { timeframe: string; start: string; end: string }, b: { timeframe: string; start: string; end: string }) =>
        barsOf(b) - barsOf(a),
    )[0];
  expect(seedRun).toBeTruthy();
  // Size the walk-forward windows to the run so at least one window fits while
  // the eager study stays quick.
  const seedBars = barsOf(seedRun);
  const windowBars =
    seedBars >= 150 ? 50 : seedBars >= 40 ? 10 : Math.max(2, Math.floor(seedBars / 4));
  await page.locator("#bt-strategy").selectOption(seedRun.strategy_id);
  await page.locator("#bt-version").selectOption(seedRun.version_id);
  await page.locator("#bt-instrument").selectOption(seedRun.instrument_id);
  await page.locator("#bt-timeframe").selectOption(seedRun.timeframe);
  await page.locator("#bt-start").fill(localDateTimeInput(Date.parse(seedRun.start)));
  await page.locator("#bt-end").fill(localDateTimeInput(Date.parse(seedRun.end)));

  const drawer = await openExtra(page);
  await chooseExtraSection(drawer, "Sweeps and walk-forward");
  await expect(drawer.getByRole("heading", { name: "Portfolio backtest" })).toBeVisible();
  await drawer.locator("#parameter-grid").fill('{"fast": [5, 10]}');
  await drawer.locator("#train-bars").fill(String(windowBars));
  await drawer.locator("#test-bars").fill(String(windowBars));

  await drawer.getByRole("button", { name: "Run parameter sweep" }).click();
  await expect(drawer.getByText("Parameter sweep queued.")).toBeVisible({ timeout: 30000 });
  await expect(drawer.getByRole("cell", { name: "sweep" }).last()).toBeVisible();

  await drawer.getByRole("button", { name: "Run walk-forward" }).click();
  // In local runs the study runs inside the request and can take a while.
  await expect(drawer.getByText("Walk-forward study queued.")).toBeVisible({ timeout: 180000 });
  await expect(drawer.getByRole("cell", { name: "walkforward" }).last()).toBeVisible();

  const versionId = seedRun.version_id;
  const instrumentId = seedRun.instrument_id;
  const now = Date.now();
  const portfolioName = `E2E Portfolio ${now}`;
  await drawer.getByLabel("Portfolio name").fill(portfolioName);
  await drawer
    .getByLabel("Portfolio legs (JSON array)")
    .fill(
      JSON.stringify([
        { version_id: versionId, instrument_id: instrumentId, weight: "1" },
        { version_id: versionId, instrument_id: instrumentId, weight: "1" },
      ]),
    );
  await drawer.getByRole("button", { name: "Run portfolio backtest" }).click();
  await expect(drawer.getByText("Portfolio backtest queued.")).toBeVisible({ timeout: 30000 });
  await expect(drawer.locator("tr", { hasText: portfolioName })).toBeVisible();
});
