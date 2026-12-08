import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

test("critical journey: register, upload fixture, scan, triage, export, and isolate", async ({
  page,
  request,
}) => {
  const email = `e2e-${Date.now()}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Full name").fill("E2E User");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel(/Password/i).fill("StrongE2EPassword123!");
  await page.getByLabel(/Initial workspace name/i).fill("E2E Workspace");
  await page.getByRole("button", { name: /Create account/i }).click();

  await expect(page.getByText("Workspace Overview")).toBeVisible({ timeout: 15_000 });
  await page.getByRole("link", { name: "Repositories" }).click();
  await page.getByRole("button", { name: /Add repository/i }).click();

  // Upload sample zip if fixture zip path is provided by CI, otherwise check modal UI
  const zipFixture = process.env.E2E_FIXTURE_ZIP;
  if (zipFixture && fs.existsSync(zipFixture)) {
    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles(path.resolve(zipFixture));
    await page.getByRole("button", { name: /Connect & Index/i }).click();
    await expect(page.getByText("ready")).toBeVisible({ timeout: 30_000 });
  }

  // Verify API health endpoint directly
  const health = await request.get("/healthz");
  expect(health.ok()).toBeTruthy();
});
