const {
  chromium,
  expect,
} = require("../frontend/node_modules/@playwright/test");
const baseURL = "http://127.0.0.1:" + Number(process.argv[2]);
(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({ baseURL });
    const req = page.request;
    for (const path of ["/docs", "/openapi.json", "/api/v1/invalid", "/.env"]) {
      expect((await req.get(path)).status()).toBe(404);
    }
    expect((await req.get("/api/v1/auth/me")).status()).toBe(401);
    expect((await req.get("/api/v1/health")).status()).toBe(200);
    const response = await page.goto("/operations");
    expect(response.headers()["content-security-policy"]).toContain(
      "frame-ancestors 'none'",
    );
    await page.getByLabel("Email address").fill("owner@example.com");
    await page.locator("#password").fill(process.env.TEST_PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(
      page.getByRole("heading", { name: "Operations", exact: true }),
    ).toBeVisible({ timeout: 20000 });
    const cookie = (await page.context().cookies()).find(
      (c) => c.name === "sg_session",
    );
    expect(cookie).toMatchObject({
      secure: true,
      httpOnly: true,
      sameSite: "Strict",
    });
    const me = await (await req.get("/api/v1/auth/me")).json();
    expect(me.role).toBe("admin");
    expect(
      (await req.post("/api/v1/operations/erp", { data: {} })).status(),
    ).toBe(403);
    const headers = { "X-CSRF-Token": me.csrf, "X-SupplyGuard": "web" };
    const erp = await req.post("/api/v1/operations/erp", { data: {}, headers });
    expect((await erp.json()).version).toBe(1);
    const query = await req.post("/api/v1/analytics/ask", {
      headers,
      data: { question: "Total products" },
    });
    expect((await query.json()).rows[0].value).toBe(3);
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.locator("#password")).toBeVisible();
    expect((await req.get("/api/v1/auth/me")).status()).toBe(401);
    for (let i = 0; i < 12; i++) {
      const result = await req.post("/api/v1/auth/login", { data: {} });
      expect(result.status()).toBe(i === 11 ? 429 : 422);
    }
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
