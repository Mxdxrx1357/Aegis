import { expect, test } from "@playwright/test";

const DEMO_EMAIL = "demo@aegis.test";
const DEMO_PASSWORD = "Vault-9-River-2026!";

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

  await expect(page.getByRole("heading", { name: "Automatic trading" })).toBeVisible();
  const pauseButton = page.getByRole("button", { name: "Pause all automatic links" });
  await expect(pauseButton).toBeVisible();
  await pauseButton.click();
  await expect(
    page.getByText("Kill switch is on. All automatic strategy links in this workspace are paused."),
  ).toBeVisible();
  await page.getByRole("button", { name: "Resume all automatic links" }).click();
  await expect(
    page.getByText(
      "Kill switch is off. Automatic strategy links can place orders when closed candles arrive from the real-time stream or catch-up.",
    ),
  ).toBeVisible();

  // The new account form includes the slippage field.
  await expect(page.getByLabel("Slippage (bps)")).toBeVisible();

  // Select the seeded demo account and check the equity history chart.
  await page.getByRole("button", { name: /Paper Desk/ }).click();
  await expect(page.getByRole("heading", { name: "Equity history" })).toBeVisible();
  await expect(page.getByRole("img", { name: "Equity history" })).toBeVisible();

  // Place a small order on the demo account and see it in the orders table.
  await page.locator("#order-quantity").fill("0.001");
  await page.getByRole("button", { name: "Place order" }).click();
  await expect(page.locator("table").last().getByText("filled").first()).toBeVisible({
    timeout: 10000,
  });
});

test("viewing a completed backtest and its analysis metrics", async ({ page }) => {
  await signInDemo(page);
  await page.goto("/backtests");

  const runItem = page.getByRole("button", { name: /Momentum v\d+ on BTCUSDT/ }).first();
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

  await expect(
    page.getByRole("heading", { name: "Portfolio limits and exposures" }),
  ).toBeVisible();
  await page.getByLabel("Max gross exposure").fill("100000");
  await page.getByRole("button", { name: "Save portfolio limits" }).click();
  await expect(page.getByText("Portfolio limits saved.")).toBeVisible({
    timeout: 10000,
  });
  await expect(page.getByText("Gross exposure", { exact: true })).toBeVisible();
  await expect(page.getByText("Net exposure", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: /Paper Desk/ }).click();
  await expect(page.getByRole("heading", { name: "Link performance" })).toBeVisible();
  await expect(page.getByText("Fees").first()).toBeVisible({ timeout: 10000 });
  await expect(page.getByText("Slippage cost").first()).toBeVisible();
  await expect(page.getByText("Max drawdown").first()).toBeVisible();

  await expect(page.getByRole("button", { name: "Pause account" })).toBeVisible();
  await page.getByRole("button", { name: "Pause account" }).click();
  await expect(page.getByText("Account kill switch is on.")).toBeVisible({
    timeout: 10000,
  });
  await page.getByRole("button", { name: "Resume account" }).click();
  await expect(page.getByRole("button", { name: "Pause account" })).toBeVisible({
    timeout: 10000,
  });
});
