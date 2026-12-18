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
  await expect(page.getByText(email)).toBeVisible();
  return { email, password };
}

async function signInDemo(page: import("@playwright/test").Page) {
  await page.goto("/");
  await page.getByLabel("Email").fill(DEMO_EMAIL);
  await page.getByLabel("Password").fill(DEMO_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText(DEMO_EMAIL)).toBeVisible();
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
    page.getByText("Kill switch is off. Automatic strategy links can place orders when candles arrive."),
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
