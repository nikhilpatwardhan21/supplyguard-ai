import { test, expect } from "@playwright/test";
test("analyse a version, inspect failing records and reopen saved results", async ({
  page,
}, info) => {
  const source = "QA " + info.project.name;
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await page.goto("/");
  await page.getByLabel("Email address").fill("admin@north.example.com");
  await page.locator("#password").fill(process.env.DEMO_PASSWORD!);
  await click("Sign in");
  await page.getByRole("link", { name: "Data sources" }).click();
  await click("Register source");
  await page.getByLabel("Source name").fill(source);
  await click("Save source");
  await expect(page.getByText(source, { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Datasets" }).click();
  await click("Import dataset");
  await page
    .getByRole("combobox", { name: "Data source", exact: true })
    .selectOption({ label: source + " · Products" });
  await page
    .getByLabel("Dataset name")
    .fill("Quality demo " + info.project.name);
  await page.locator("[type=file]").setInputFiles({
    name: "products.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      "sku,name,price\nA1,Motor,20\nA2,Bearing,-4\nA3,Housing,bad-number",
    ),
  });
  await click("Preview file");
  await click("Confirm import");
  await page.getByRole("link", { name: "View data quality" }).click();
  await click("Run checks");
  await expect(page.getByText("Health score")).toBeVisible();
  // All cells populated, keys unique, 9 of 11 validity checks passed.
  await expect(page.locator(".ring")).toContainText(
    ((2500 + 2500 + (2000 * 9) / 11) / 70).toFixed(2),
  );
  await page.screenshot({
    path: "test-results/" + info.project.name + "-quality.png",
    fullPage: true,
  });
  const fits = async () =>
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  await fits();
  await page.getByRole("button", { name: /^Validity/ }).click();
  await page.getByRole("button", { name: /Invalid format/ }).click();
  await expect(page.getByText("Original values")).toBeVisible();
  await expect(
    page.getByText("bad-number", { exact: true }).last(),
  ).toBeVisible();
  await fits();
  await click("Columns");
  await page.locator("summary").filter({ hasText: "price" }).click();
  await expect(
    page.locator("details[open]").getByText("Invalid formats"),
  ).toBeVisible();
  await click("Anomalies");
  await expect(page.getByText(/Anomaly signals/)).toBeVisible();
  await click("Settings");
  await page.getByLabel("Maximum age (days)").fill("45");
  await click("Apply and run");
  await expect(page.locator(".runrow")).toHaveCount(2);
  await page.reload();
  await expect(page.locator(".runrow")).toHaveCount(2);
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/analyse?version=1", async (route) => {
    await gate;
    await route.continue();
  });
  await click("Run checks");
  await expect(page.getByText("Analysing…")).toBeVisible();
  await click("Issues");
  release();
  await expect(page.getByRole("button", { name: "Run checks" })).toBeEnabled();
  await expect(page.getByRole("button", { name: "Issues" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await page.getByRole("button", { name: /Positive price/ }).click();
  await click("Investigate issue");
  await expect(page.getByText("Rule-based summary")).toBeVisible();
  await page.getByLabel("Proposed price").fill("24");
  await page.getByLabel("Reviewer notes").fill("Checked supplier list");
  await click("Save proposal");
  await expect(page.getByText(/Field checks passed/)).toBeVisible();
  await click("Defer");
  await expect(page.locator(".approvals .heading strong")).toHaveText(
    "Deferred",
  );
  await page.reload();
  await expect(page.getByLabel("Proposed price")).toHaveValue("24");
  await click("Approve correction");
  await expect(page.getByText("Outcome · Approved")).toBeVisible();
  await expect(page.getByText(/Revision 2/)).toBeVisible();
  await fits();
  await click("Reverse with new version");
  await expect(page.getByText("Outcome · Reversed")).toBeVisible();
  await expect(page.getByText(/Revision 3/)).toBeVisible();
});
