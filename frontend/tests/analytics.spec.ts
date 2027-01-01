import { test, expect } from "@playwright/test";
test("analyst can ask, inspect, export and resume a safe answer", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByLabel("Email address").fill("analyst@north.example.com");
  await page.locator("#password").fill(process.env.DEMO_PASSWORD!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: "SQL copilot" }).click();
  const input = page.getByLabel("Business question");
  await input.fill("Total products");
  await input.press("Enter");
  await expect(page.getByRole("heading", { name: /\d+ rows/ })).toBeVisible();
  await page.getByText("Source, filters and SQL").click();
  await expect(page.locator("pre")).toContainText("analytics.product_quality");
  const download = page.waitForEvent("download");
  await page.getByText("Export CSV").click();
  expect((await download).suggestedFilename()).toBe("supplyguard.csv");
  await page.getByRole("button", { name: "Yes", exact: true }).click();
  await expect(page.getByText(/Feedback saved/)).toBeVisible();
  await page.getByText("Break that down by system").click();
  await expect(
    page.getByText(/Following up on products by system/),
  ).toBeVisible();
  await input.fill("select * from users");
  await input.press("Enter");
  await expect(page.getByRole("alert")).toContainText(
    "approved business metrics",
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});
