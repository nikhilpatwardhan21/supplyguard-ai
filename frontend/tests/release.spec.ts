import { execFileSync } from "node:child_process";
import { test, expect } from "@playwright/test";

test("steward release walkthrough", async ({ page }, info) => {
  test.setTimeout(120000);
  expect(process.env.TEST_URL).toBe("http://127.0.0.1:5181");
  expect(process.env.WEB_PORT).toBe("5181");
  const seed = () =>
    JSON.parse(
      execFileSync(
        "python",
        ["../scripts/prepare_demo.py", "--suffix", info.project.name],
        { encoding: "utf8" },
      ),
    );
  const ids = seed();
  expect(seed()).toEqual(ids);
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await page.goto("/");
  await page.getByLabel("Email address").fill("steward@north.example.com");
  await page.locator("#password").fill(process.env.DEMO_PASSWORD!);
  let resume!: () => void;
  const pending = new Promise<void>((resolve) => {
    resume = resolve;
  });
  await page.route(
    /\/operations\/overview\b/,
    async (route) => {
      await pending;
      await route.continue();
    },
    { times: 1 },
  );
  await click("Sign in");
  await expect(page.getByText("Loading overview…")).toBeVisible();
  resume();
  await page.getByLabel("Uploaded from").fill("2099-01-01");
  await expect(page.getByText(/No imports in this range/)).toBeVisible();
  await page.goto("/matching");
  const choices = page.getByLabel("Saved comparisons");
  const depot = choices.locator("option").filter({
    hasText: "Synthetic Depot " + info.project.name,
  });
  await choices.selectOption((await depot.getAttribute("value"))!);
  await page.getByRole("button", { name: /Depot-20.*Supplier-20/ }).click();
  await expect(page.locator(".proof")).toContainText("2400");
  await page.goto("/quality?dataset=" + ids.Depot);
  await click("Run checks");
  await expect(page.getByText("Health score")).toBeVisible();
  await click("Anomalies");
  await expect(
    page.getByRole("button", { name: /Statistical outlier/ }).first(),
  ).toBeVisible();
  await click("Issues");
  await page
    .getByRole("button", { name: /Missing value/ })
    .first()
    .click();
  await click("Investigate issue");
  await page.getByLabel("Proposed price").fill("2400");
  await page
    .getByLabel("Reviewer notes")
    .fill("Synthetic Supplier MX20 price verified in INR per EA");
  await click("Save proposal");
  await expect(page.getByText(/Field checks passed/)).toBeVisible();
  await click("Approve correction");
  await expect(page.getByText("Outcome · Approved")).toBeVisible();
  await expect(page.getByText(/Revision 2/)).toBeVisible();
  await expect(page.getByText(/Revision 2/)).toContainText("Health");
  await page.goto("/operations");
  await expect(page.getByText("workflow.approve").first()).toBeVisible();
  await expect(page.getByText(/Abt\u2013Buy matching/)).toBeVisible();
  await page.goto("/analytics");
  const ask = async (q: string) => {
    await page.getByLabel("Business question").fill(q);
    await click("Ask");
  };
  await ask("Which sources have unresolved duplicates?");
  await expect(page.getByRole("table")).toContainText(
    "Synthetic Branch " + info.project.name,
  );
  await page.getByText("Source, filters and SQL").click();
  await expect(page.locator("pre")).toContainText(
    "analytics.remediation_history",
  );
  await click("Show chart");
  await expect(page.locator(".sgBar").first()).toBeVisible();
  await expect(
    page
      .locator(".sgBar")
      .filter({ hasText: "Synthetic Branch " + info.project.name }),
  ).toContainText(/1 pair\b/);
  await page.screenshot({
    path: "test-results/" + info.project.name + "-release.png",
    fullPage: true,
  });
  await ask("Top five");
  await expect(page.locator(".sgAnswer")).toContainText("Up to 5 rows");
});
