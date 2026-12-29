import { expect, test } from "@playwright/test";
import fs from "node:fs";

const baseURL = process.env.E2E_BASE_URL || "http://127.0.0.1:8080";

test("critical journey: index, scan, triage, inspect AI payload, export, and isolate", async ({
  browser,
  page,
}) => {
  const zipFixture = process.env.E2E_FIXTURE_ZIP;
  expect(zipFixture, "E2E_FIXTURE_ZIP must point to the generated sample archive").toBeTruthy();
  expect(fs.existsSync(zipFixture!), `Sample archive not found: ${zipFixture}`).toBe(true);

  const email = `e2e-${Date.now()}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Full name").fill("E2E User");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel(/Password/i).fill("StrongE2EPassword123!");
  await page.getByLabel(/Initial workspace name/i).fill("E2E Workspace");
  await page.getByRole("button", { name: /Create account/i }).click();
  await expect(page.getByText("Workspace Overview")).toBeVisible();

  const mainNav = page.getByRole("navigation", { name: "Main navigation" });
  await mainNav.getByRole("link", { name: "Repositories", exact: true }).click();
  await page.getByRole("button", { name: "Add repository", exact: true }).first().click();
  await page.locator('input[type="file"]').setInputFiles(zipFixture!);
  await page.getByPlaceholder("my-service").fill("E2E Sample");
  await page.getByRole("button", { name: /Connect & Index/i }).click();

  const repositoryLink = page.getByRole("link", { name: /e2e-sample$/i });
  await expect(page.getByText("ready", { exact: true })).toBeVisible({ timeout: 120_000 });
  await expect(repositoryLink).toBeVisible();
  const repositoryPath = await repositoryLink.getAttribute("href");
  expect(repositoryPath).toMatch(/^\/repositories\/[0-9a-f-]+$/i);
  const repositoryId = repositoryPath!.split("/").at(-1)!;
  await repositoryLink.click();

  await page.getByRole("button", { name: "Code Explorer" }).click();
  await page.getByRole("button", { name: "main.py", exact: true }).click();
  await expect(page.getByText(/class Greeter/)).toBeVisible();

  await page.getByRole("button", { name: "Run scan" }).click();
  await expect(page.getByRole("button", { name: "Scans & Compare" })).toBeVisible();
  await expect(page.getByText("succeeded", { exact: true })).toBeVisible({ timeout: 120_000 });

  await page.getByRole("button", { name: /^Findings \(/ }).click();
  const firstFindingLink = page.locator("tbody tr a").first();
  await expect(firstFindingLink).toBeVisible({ timeout: 30_000 });
  const findingPath = await firstFindingLink.getAttribute("href");
  expect(findingPath).toMatch(/^\/findings\/[0-9a-f-]+$/i);
  const findingId = findingPath!.split("/").at(-1)!;
  await firstFindingLink.click();

  const triageCard = page.getByRole("heading", { name: "Triage & Assignment" }).locator("..");
  await triageCard.locator("select").first().selectOption("in_review");
  await triageCard.getByPlaceholder("Reason for status change...").fill("Verified in browser E2E");
  await triageCard.getByRole("button", { name: "Save triage update" }).click();
  await expect(page.getByText("in review", { exact: true }).first()).toBeVisible();

  // Configure a local provider and exercise Repozen's no-network payload preview.
  await mainNav.getByRole("link", { name: "Settings", exact: true }).click();
  await page.getByRole("button", { name: "AI & Privacy" }).click();
  await page.getByLabel("AI Provider Mode").selectOption("ollama");
  await page.getByRole("button", { name: "Save AI configuration" }).click();
  await expect(page.getByText("AI provider configuration saved.")).toBeVisible();

  await mainNav.getByRole("link", { name: "AI Assistant", exact: true }).click();
  await page.getByText("Target repository").locator("..").getByRole("combobox").selectOption(repositoryId);
  await page
    .getByPlaceholder(/Where is authentication handled/)
    .fill("How does Greeter greet callers, and where is API_KEY configured?");
  await page.getByLabel("Preview outbound payload only").check();
  await page.getByRole("button", { name: "Preview" }).click();
  await expect(page.getByText(/Outbound payload preview generated/)).toBeVisible();
  await expect(page.getByRole("heading", { name: /Evidence Citations/ })).toBeVisible();
  const payloadHeading = page.getByRole("heading", { name: "Redacted Outbound Payload Preview" });
  const payloadPreview = payloadHeading.locator("..").locator("pre");
  await expect(payloadPreview).toBeVisible();
  await expect(payloadPreview).toContainText("settings.py");
  await expect(payloadPreview).not.toContainText("Xk9mQ2vLp7Rt4Wz8Bn3Yc6");

  await mainNav.getByRole("link", { name: "Reports", exact: true }).click();
  await page.getByLabel("Scope").selectOption(repositoryId);
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download SARIF report" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/\.sarif$/i);
  await expect(page.getByText(/Downloaded .*\.sarif/)).toBeVisible();

  const outsiderContext = await browser.newContext({ baseURL });
  try {
    const outsiderPage = await outsiderContext.newPage();
    await outsiderPage.goto("/register");
    await outsiderPage.getByLabel("Full name").fill("E2E Outsider");
    await outsiderPage.getByLabel("Email address").fill(`outsider-${Date.now()}@example.com`);
    await outsiderPage.getByLabel(/Password/i).fill("StrongE2EPassword123!");
    await outsiderPage.getByLabel(/Initial workspace name/i).fill("Outsider Workspace");
    await outsiderPage.getByRole("button", { name: /Create account/i }).click();
    await expect(outsiderPage.getByText("Workspace Overview")).toBeVisible();

    const accessStatuses = await outsiderPage.evaluate(async ({ repositoryId, targetFindingId }) => {
      const paths = [
        `/api/v1/repositories/${repositoryId}`,
        `/api/v1/findings/${targetFindingId}`,
      ];
      return Promise.all(paths.map(async (path) => (await fetch(path)).status));
    }, { repositoryId, targetFindingId: findingId });
    expect(accessStatuses).toEqual([404, 404]);

    await outsiderPage.goto(repositoryPath!);
    await expect(outsiderPage.getByRole("alert")).toBeVisible();
    await expect(outsiderPage.getByRole("heading", { name: /e2e-sample/i })).toHaveCount(0);
  } finally {
    await outsiderContext.close();
  }
});
