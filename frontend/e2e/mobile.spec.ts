import { expect, test, type Page } from "@playwright/test";

const DEMO_EMAIL = "demo@aegis.test";
const DEMO_PASSWORD = "Vault-9-River-2026!";
const MOBILE = { width: 390, height: 844 };

type TableReport = { heading: string; rows: number; cols: number };

async function signInDemo(page: Page) {
  // Sessions are bound to the browser's device details on the server. A rare
  // dev-server race can drop the cookie right after login, so confirm the
  // session still answers before handing the page to the test, and sign in
  // again if it does not.
  for (let attempt = 0; attempt < 3; attempt += 1) {
    await page.goto("/");
    await page.getByLabel("Email").fill(DEMO_EMAIL);
    await page.getByLabel("Password").fill(DEMO_PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    // The user's email is hidden on narrow screens; the header shows a sign-out
    // button once the session is active.
    await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible({
      timeout: 20000,
    });
    const alive = await page.evaluate(async () => {
      const response = await fetch("/api/v1/auth/me/", { credentials: "include" });
      return response.status === 200;
    });
    if (alive) return;
  }
}

async function auditLayout(page: Page): Promise<{ problems: string[]; tables: TableReport[] }> {
  return page.evaluate((viewportWidth: number) => {
    const problems = new Set<string>();
    const main = document.querySelector("main");
    if (!main || main.getAttribute("data-mobile") !== "true") {
      problems.add("page is not in mobile layout mode");
    }
    const doc = document.documentElement;
    if (doc.scrollWidth > viewportWidth + 1) {
      problems.add(`page scrolls horizontally (${doc.scrollWidth}px > ${viewportWidth}px)`);
    }
    document.querySelectorAll(".table-wrap").forEach((wrap, index) => {
      if (wrap.scrollWidth > wrap.clientWidth + 1) {
        problems.add(
          `table-wrap ${index} scrolls inside itself (${wrap.scrollWidth}px > ${wrap.clientWidth}px)`,
        );
      }
    });
    const tables = Array.from(document.querySelectorAll("table")).map((table, index) => {
      const heading =
        table.closest("section.card")?.querySelector("h2, h3")?.textContent?.trim() ||
        `table ${index}`;
      const ths = Array.from(table.querySelectorAll("thead th"));
      const rows = Array.from(table.querySelectorAll("tbody tr"));
      const tds = Array.from(table.querySelectorAll("tbody td"));
      tds.forEach((cell) => {
        const rect = cell.getBoundingClientRect();
        if (rect.left < -1 || rect.right > viewportWidth + 1) {
          problems.add(`cell outside the page in "${heading}"`);
        }
        if (cell.scrollWidth > cell.clientWidth + 1) {
          problems.add(`clipped cell in "${heading}"`);
        }
        if (!cell.getAttribute("data-label")) {
          problems.add(`cell in "${heading}" has no data-label`);
        }
      });
      if (rows.length > 0 && tds.length > 0) {
        if (getComputedStyle(rows[0]).display !== "block") {
          problems.add(`rows are not stacked as cards in "${heading}"`);
        }
        if (getComputedStyle(tds[0]).display !== "block") {
          problems.add(`cells are not stacked as cards in "${heading}"`);
        }
      }
      return { heading, rows: rows.length, cols: ths.length };
    });
    return { problems: Array.from(problems), tables };
  }, MOBILE.width);
}

test("mobile 390px layout: every logged-in route fits and every table stacks", async ({
  page,
}) => {
  test.setTimeout(180000);
  await page.setViewportSize(MOBILE);
  await signInDemo(page);

  const routes: { path: string; minTables: number }[] = [
    // "/" is the Strategies page.
    { path: "/", minTables: 0 },
    { path: "/backtests", minTables: 0 },
    { path: "/paper", minTables: 1 },
    { path: "/brokers", minTables: 2 },
    { path: "/operations", minTables: 1 },
  ];

  for (const route of routes) {
    if (route.path === "/paper") {
      await page.goto("/paper");
      await page.getByRole("button", { name: /Paper Desk/ }).click();
      // The orders table is one tab click away on the terminal layout.
      const ordersTab = page.getByRole("tab", { name: /Orders/ });
      await expect(ordersTab).toBeVisible({ timeout: 20000 });
      await ordersTab.click();
      await expect(
        page.locator("#panel-body").getByText("filled").first(),
      ).toBeVisible({ timeout: 20000 });
    } else if (route.path === "/brokers") {
      await page.goto("/brokers");
      const select = page.locator("#broker-connection");
      await expect(select).toBeVisible({ timeout: 20000 });
      const options = await select.locator("option").allTextContents();
      const seeded = options.findIndex((option) => option.includes("Demo Broker"));
      if (seeded < 0) {
        throw new Error(
          "No 'Demo Broker' connection found. Run manage.py prepare_e2e before the browser tests.",
        );
      }
      await select.selectOption({ index: seeded });
      await expect(page.getByRole("heading", { name: "Orders", exact: true })).toBeVisible({
        timeout: 20000,
      });
    } else if (route.path === "/operations") {
      await page.goto("/operations");
      const drawer = page.getByRole("dialog", { name: "Extra options" });
      await page.getByRole("button", { name: "Extra options" }).click();
      await expect(drawer).toBeVisible({ timeout: 20000 });
      await drawer.locator(".extra-item", { hasText: "Alert settings" }).click();
      await expect(drawer.getByRole("heading", { name: "Alert settings" })).toBeVisible({
        timeout: 20000,
      });
      // Make sure the alert deliveries table has a real row to check.
      const emailEnabled = drawer.getByLabel("Email alerts enabled");
      const wasEnabled = await emailEnabled.isChecked();
      if (!wasEnabled) {
        await emailEnabled.check();
        await drawer.getByRole("button", { name: "Save alert settings" }).click();
        await expect(drawer.getByText("Alert settings saved.")).toBeVisible({ timeout: 10000 });
      }
      await drawer.getByRole("button", { name: "Send test alert" }).click();
      await expect(drawer.getByText("Test alert sent.")).toBeVisible({ timeout: 10000 });
      await drawer.getByRole("button", { name: /All extra options/ }).click();
      await drawer.locator(".extra-item", { hasText: "Alert deliveries" }).click();
      await expect(drawer.getByRole("heading", { name: "Alert deliveries" })).toBeVisible();
      await drawer.getByLabel("Delivery filter").selectOption("all");
      await expect(drawer.getByText("Test alert from workspace settings.").first()).toBeVisible({
        timeout: 10000,
      });
      const audit = await auditLayout(page);
      expect(audit.problems, `layout problems on ${route.path}`).toEqual([]);
      const deliveries = audit.tables.find((table) => table.heading === "Alert deliveries");
      expect(deliveries, "alert deliveries table").toBeTruthy();
      expect(deliveries!.rows).toBeGreaterThan(0);
      if (!wasEnabled) {
        await drawer.getByRole("button", { name: /All extra options/ }).click();
        await drawer.locator(".extra-item", { hasText: "Alert settings" }).click();
        await expect(drawer.getByRole("heading", { name: "Alert settings" })).toBeVisible();
        await drawer.getByLabel("Email alerts enabled").uncheck();
        await drawer.getByRole("button", { name: "Save alert settings" }).click();
        await expect(drawer.getByText("Alert settings saved.")).toBeVisible({ timeout: 10000 });
      }
      continue;
    } else {
      await page.goto(route.path);
      await expect(page.locator("main")).toBeVisible({ timeout: 20000 });
    }
    // Tables render after the page heading and the data requests finish, so
    // wait for the expected tables instead of a fixed pause; the dev server
    // can take several seconds to answer.
    await expect
      .poll(() => page.locator("main table").count(), { timeout: 30000 })
      .toBeGreaterThanOrEqual(route.minTables);
    await page.waitForTimeout(500);
    const audit = await auditLayout(page);
    expect(audit.problems, `layout problems on ${route.path}`).toEqual([]);
    expect(
      audit.tables.length,
      `expected at least ${route.minTables} table(s) on ${route.path}`,
    ).toBeGreaterThanOrEqual(route.minTables);
  }
});
