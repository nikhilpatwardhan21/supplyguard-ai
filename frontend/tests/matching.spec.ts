import { test, expect } from "@playwright/test";
test("compare catalogues and record a distinct pair without merging", async ({
  page,
}, info) => {
  const req = page.request;
  const headers: Record<string, string> = { "X-SupplyGuard": "web" };
  const login = await req.post("/api/v1/auth/login", {
    headers,
    data: {
      email: "steward@north.example.com",
      password: process.env.DEMO_PASSWORD,
    },
  });
  expect(login.ok()).toBeTruthy();
  headers["X-CSRF-Token"] = (await login.json()).csrf;
  const source = await req.post("/api/v1/sources", {
    headers,
    data: { name: "Procurement " + info.project.name, domain: "Products" },
  });
  const source_id = (await source.json()).id;
  async function upload(title: string, rows: string) {
    const name = title + " " + info.project.name;
    const multipart = {
      name,
      source_id,
      file: {
        name: "items.csv",
        mimeType: "text/csv",
        buffer: Buffer.from(
          "sku,name,manufacturer,description,price,currency\n" + rows,
        ),
      },
    };
    const res = await req.post("/api/v1/datasets/upload", {
      headers,
      multipart,
    });
    expect(res.ok()).toBeTruthy();
    const p = await res.json();
    const saved = await req.post(
      "/api/v1/datasets/" + p.id + "/confirm-mapping",
      {
        headers,
        multipart: {
          ...multipart,
          mapping: JSON.stringify(p.mapping),
          checksum: p.checksum,
        },
      },
    );
    expect(saved.ok()).toBeTruthy();
    return p.id;
  }
  const a = await upload(
    "Warehouse",
    "S1,Sony Drive KDL123 32GB,Sony,Compact portable drive,120,USD",
  );
  const b = await upload(
    "Vendor",
    "B1,Sony Drive KDL123 32 GB,Sony,Portable compact drive,128,USD\nB2,Sony Drive KDL987 64GB,Sony,Portable drive,194,USD",
  );
  await page.goto("/matching");
  await page.getByLabel("Source catalogue").selectOption(a);
  await page.getByLabel("Compare with").selectOption(b);
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await click("Find matches");
  await expect(
    page.getByLabel("Saved comparisons").locator("option:checked"),
  ).toContainText("Warehouse " + info.project.name, { timeout: 30000 });
  await expect(
    page.getByRole("heading", { name: "2 candidate pairs" }),
  ).toBeVisible({ timeout: 30000 });
  await page.getByRole("button", { name: /B2/ }).click();
  await expect(page.getByText("Model codes differ")).toBeVisible();
  await expect(page.getByText("Capacities differ")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: "test-results/" + info.project.name + "-matches.png",
    fullPage: true,
  });
  for (const [button, decision] of [
    ["Investigate", "Investigate"],
    ["Merge review", "Merge review"],
    ["Defer", "Deferred"],
    ["Mark distinct", "Distinct"],
  ]) {
    await click(button);
    await expect(page.locator(".proof [role=status]")).toContainText(
      "Saved decision · " + decision,
    );
    await expect(
      page.getByRole("button", { name: button, exact: true }),
    ).toHaveAttribute("aria-pressed", "true");
    await expect(
      page.getByRole("button", { name: button, exact: true }),
    ).toBeDisabled();
  }
  await expect(
    page.getByRole("button", { name: /B2.*Distinct/ }),
  ).toBeVisible();
  await page.reload();
  await page.getByLabel("Review status").selectOption("Distinct");
  await expect(page.getByRole("button", { name: /B2/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /B1/ })).toHaveCount(0);
  await page.getByRole("button", { name: /B2/ }).click();
  await expect(page.locator(".proof [role=status]")).toContainText(
    "Saved decision · Distinct",
  );
  await click("Investigate");
  await expect(page.getByText(/outside this view/)).toBeVisible();
  await page.getByLabel("Review status").selectOption("Investigate");
  await expect(
    page.getByRole("button", { name: /B2.*Investigate/ }),
  ).toBeVisible();
  await page.getByRole("button", { name: /B2.*Investigate/ }).click();
  await click("Open investigation");
  await expect(
    page.getByRole("button", { name: "Approve merge" }),
  ).toBeDisabled();
  await expect(page.getByText("Canonical product proposal")).toBeVisible();
  await page.screenshot({
    path: "test-results/" + info.project.name + "-approval.png",
    fullPage: true,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await click("Mark distinct");
  await expect(page.locator(".approvals .heading strong")).toHaveText(
    "Distinct",
  );
});
