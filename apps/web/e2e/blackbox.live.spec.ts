import { expect, test } from "@playwright/test";

test.describe("APPMO Studio Live Black-Box E2E (Real Backend, Zero Mocks)", () => {
  test.skip(
    process.env.LIVE_API !== "1",
    "Set LIVE_API=1 with FastAPI running on 127.0.0.1:8000 to run live black-box E2E.",
  );

  test("full user flow against live FastAPI backend (Plan -> Async SSE Generate -> Mutate -> DPO)", async ({
    page,
  }) => {
    test.setTimeout(90_000);

    await page.goto("/");

    // 1. Live /health check
    await expect(page.getByText("APPMO Studio")).toBeVisible();
    await expect(page.getByText("API Online")).toBeVisible({ timeout: 10_000 });

    // 2. Live POST /v1/plan (default 7/8 D dorian prompt)
    await page.getByRole("button", { name: "Plan Blueprint" }).click();
    await expect(page.getByText(/Blueprint ready/)).toBeVisible({ timeout: 25_000 });

    // 3. Live POST /v1/generate/async + real SSE stream /v1/jobs/{id}/events
    await page.getByRole("button", { name: /Generate/i }).click();
    await expect(page.getByText(/Generated \d+ ranked multi-track candidates/)).toBeVisible({
      timeout: 30_000,
    });
    await expect(page.locator("canvas")).toBeVisible();

    // 4. Switch Vertical Layering intensity (Calm -> Combat)
    await page.getByRole("button", { name: "Calm" }).click();
    await page.getByRole("button", { name: "Combat" }).click();

    // 5. Live POST /v1/mutate + automatic POST /v1/feedback (DPO pair)
    await page.getByRole("button", { name: /Mutate/i }).click();
    await expect(page.getByText(/locked tracks preserved 100%/)).toBeVisible({
      timeout: 30_000,
    });

    // 6. Verify MIDI export button is visible & clickable
    await expect(page.getByRole("button", { name: /Export \.mid/i })).toBeVisible();
  });
});
