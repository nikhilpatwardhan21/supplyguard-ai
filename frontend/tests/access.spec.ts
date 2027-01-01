import { test, expect, type Page } from "@playwright/test";
async function login(page: Page, account: string) {
  await page.goto("/");
  await page.getByLabel("Email address").fill(account + ".example.com");
  await page.locator("#password").fill(process.env.DEMO_PASSWORD!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await page.getByRole("link", { name: "Data sources" }).click();
  await expect(
    page.getByRole("heading", { name: "Data sources" }),
  ).toBeVisible();
  await expect(page.getByText(/PostgreSQL connected/)).toBeVisible();
}
async function logout(page: Page) {
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByLabel("Email address")).toBeVisible();
}
async function fits(page: Page) {
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}
test("credentials, role-specific navigation and session persistence", async ({
  page,
}, info) => {
  await page.goto("/");
  await expect(page.getByLabel("Email address")).toBeVisible();
  await page.screenshot({
    path: "test-results/" + info.project.name + "-login.png",
  });
  await fits(page);
  await page.getByLabel("Email address").fill("admin@north.example.com");
  await page.locator("#password").fill("incorrect");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText("Incorrect");
  await login(page, "admin@north");
  await page.getByRole("link", { name: "Members" }).click();
  await page.reload();
  await expect(page.getByText("analyst@north.example.com")).toBeVisible();
  await fits(page);
  await logout(page);
  await page.reload();
  await expect(page.getByLabel("Email address")).toBeVisible();
});
test("register, reject duplicate, share within tenant only", async ({
  page,
}, info) => {
  await login(page, "steward@north");
  const name = "Warehouse " + info.project.name + " " + Date.now();
  await expect(page.getByRole("link", { name: "Members" })).toHaveCount(0);
  async function add() {
    await page.getByRole("button", { name: "Register source" }).click();
    await page.getByLabel("Source name").fill(name);
    await page.getByRole("button", { name: "Save source" }).click();
  }
  await add();
  await expect(page.getByText(name)).toBeVisible();
  await fits(page);
  await page.screenshot({
    path: "test-results/" + info.project.name + "-workspace.png",
  });
  await add();
  await expect(page.getByRole("alert")).toContainText("already registered");
  await logout(page);
  await login(page, "analyst@north");
  await expect(page.getByText(name)).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Register source" }),
  ).toHaveCount(0);
  await logout(page);
  await login(page, "admin@west");
  await expect(page.getByText("No sources registered")).toBeVisible();
  await expect(page.getByText(name)).toHaveCount(0);
});
test("API outage shows a retry action", async ({ page }) => {
  await page.route("**/api/v1/auth/me", (r) => r.abort());
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("unavailable");
  await page.unroute("**/api/v1/auth/me");
  await page.getByText("Retry connection").click();
  await expect(page.getByLabel("Email address")).toBeVisible();
});
