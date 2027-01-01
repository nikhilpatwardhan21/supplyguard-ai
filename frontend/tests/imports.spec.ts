import { test, expect } from "@playwright/test";
test("map CSV, review rejected rows, export, reopen and import a new version", async ({
  page,
}, info) => {
  const source = "ERP " + info.project.name;
  const dataset = "Motor catalogue " + info.project.name;
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await page.goto("/");
  await page.getByLabel("Email address").fill("steward@north.example.com");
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
  await page.getByLabel("Dataset name").fill(dataset);
  async function upload(body: string) {
    await page.locator("[type=file]").setInputFiles({
      name: "motor.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(body),
    });
    await click("Preview file");
  }
  await upload(
    "code,name,price\nA1,Motor assembly,$249.80\nA2,Power unit,unknown-cost",
  );
  await expect(page.getByRole("alert")).toContainText("sku");
  await page.getByRole("combobox", { name: /sku \*/i }).selectOption("code");
  await expect(
    page.getByRole("button", { name: "Confirm import" }),
  ).toBeEnabled();
  await page.screenshot({
    path: "test-results/" + info.project.name + "-mapping.png",
    fullPage: true,
  });
  await click("Confirm import");
  await expect(page.getByText("Motor assembly")).toBeVisible();
  await expect(page.getByText(/price: expected/)).toBeVisible();
  await page.screenshot({
    path: "test-results/" + info.project.name + "-review.png",
    fullPage: true,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.getByLabel("Filter rows").selectOption("rejected");
  await expect(page.getByText("Motor assembly")).toHaveCount(0);
  const downloaded = page.waitForEvent("download");
  await page.getByRole("link", { name: "rejected CSV" }).click();
  expect((await downloaded).suggestedFilename()).toBe("rejected-v1.csv");
  await click("New version");
  await upload(
    "sku,name,price\nA1,Motor assembly,249.80\nA2,Power unit,121.00",
  );
  await click("Confirm import");
  await expect(
    page.getByRole("combobox", { name: "Version history" }),
  ).toHaveValue("2");
  await page
    .getByRole("combobox", { name: "Version history" })
    .selectOption("1");
  await expect(page.getByText(/price: expected/)).toBeVisible();
  await page.reload();
  await page.getByLabel("Search datasets").fill(dataset);
  await expect(page.getByText(dataset + " · v2")).toBeVisible();
  await page.getByText(dataset + " · v2").click();
  await click("New version");
  await upload(
    "sku,name,price\nA1,Motor assembly,249.80\nA2,Power unit,121.00",
  );
  await expect(page.getByRole("alert")).toContainText("already exists");
});
