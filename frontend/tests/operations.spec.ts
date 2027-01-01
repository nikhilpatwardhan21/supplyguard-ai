import { test, expect } from "@playwright/test";
test("overview, negative estimate, ERP recovery, scan and report", async ({
  page,
}, info) => {
  test.setTimeout(120000);
  await page.goto("/");
  await page.getByLabel("Email address").fill("steward@north.example.com");
  await page.locator("#password").fill(process.env.DEMO_PASSWORD!);
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const link = (name: string) => page.getByRole("link", { name, exact: true });
  await button("Sign in").click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.getByText("Net estimate · INR 75,000")).toBeVisible();
  await page.getByLabel("Extra operating costs (INR)").fill("80000");
  await expect(page.getByText("Net estimate · INR -5,000")).toBeVisible();
  await link("Operations").click();
  await button("Simulate outage").click();
  await expect(page.getByRole("alert")).toContainText("disconnected");
  await button("Retry import").click();
  await expect(page.getByRole("status")).toContainText("Version 1");
  await expect(
    page.getByText("ERP connector", { exact: false }).first(),
  ).toBeVisible();
  await button("Import version 1").click();
  await expect(page.getByRole("status")).toContainText("Already imported");
  await link("Overview").click();
  await page
    .getByRole("combobox", { name: "Dataset", exact: true })
    .selectOption({
      label: "Simulated ERP - Materials · Simulated ERP / Materials",
    });
  await expect(button("Analyse")).toHaveCount(1);
  await button("Analyse").click();
  await expect(
    page
      .getByRole("heading", { name: "Saved health trend" })
      .locator("..")
      .getByRole("table"),
  ).toBeVisible();
  const download = page.waitForEvent("download");
  await link("Export quality report").click();
  expect((await download).suggestedFilename()).toBe("quality-report.csv");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: "test-results/" + info.project.name + "-overview.png",
    fullPage: true,
  });
  await link("SQL copilot").click();
  await page.getByLabel("Dataset scope").selectOption({
    label: "Simulated ERP - Materials · Simulated ERP / Materials",
  });
  await button("Total products").click();
  await expect(page.getByRole("heading", { name: "3 rows" })).toBeVisible();
});

test("copilot charts keep dataset scope and switch back to the table", async ({
  page,
}, info) => {
  const req = page.request;
  const base = "/api/v1/";
  const headers: Record<string, string> = { "X-SupplyGuard": "web" };
  const auth = await req.post(base + "auth/login", {
    headers,
    data: {
      email: "steward@north.example.com",
      password: process.env.DEMO_PASSWORD,
    },
  });
  headers["x-csrf-token"] = (await auth.json()).csrf;
  const name = "Trend " + info.project.name;
  const src = await req.post(base + "sources", {
    headers,
    data: { name, domain: "Purchase orders" },
  });
  const multipart = {
    source_id: (await src.json()).id,
    name,
    file: {
      name: "orders.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(
        "order_id,sku,quantity,order_date,amount,currency,supplier_id\nA,X,1,2025-01-02,40,INR,S1\nB,X,2,2025-02-02,80,INR,S2",
      ),
    },
  };
  const preview = await (
    await req.post(base + "datasets/upload", { headers, multipart })
  ).json();
  const saved = await req.post(
    base + "datasets/" + preview.id + "/confirm-mapping",
    {
      headers,
      multipart: {
        ...multipart,
        checksum: preview.checksum,
        mapping: JSON.stringify(preview.mapping),
      },
    },
  );
  expect(saved.ok()).toBeTruthy();
  await page.goto("/analytics");
  await page.getByLabel("Dataset scope").selectOption(preview.id);
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await button("Monthly spend").click();
  await button("Show chart").click();
  await expect(
    page.getByRole("img", { name: "Monthly values in date order" }),
  ).toBeVisible();
  await button("Show table").click();
  await expect(page.getByRole("table")).toContainText("2025-01-01");
  await page.getByLabel("Business question").fill("Spend by supplier");
  await button("Ask").click();
  await button("Show chart").click();
  await expect(page.locator(".sgBar")).toHaveCount(2);
});
