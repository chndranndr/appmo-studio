import { expect, test } from "@playwright/test";

test("live lab keeps playback, history and MIDI export in sync", async ({ page }) => {
  test.skip(process.env.LIVE_API !== "1", "Requires FastAPI");
  test.setTimeout(120000);
  await page.goto("/");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const lab = page.locator(".lab summary");
  await page.setViewportSize({ width: 320, height: 720 });
  expect(
    await page
      .locator(".lab button")
      .evaluateAll((buttons) =>
        buttons.filter((b) => b.scrollWidth > b.clientWidth + 1).map((b) => b.textContent),
      ),
  ).toEqual([]);
  await page.setViewportSize({ width: 1280, height: 850 });
  await button("Whole Tone").click();
  await expect(lab).toContainText("whole tone");
  await button("Dorian").click();
  await button("Plan Blueprint").click();
  await page.getByRole("button", { name: /Generate/i }).click();
  await button("Play Loop").click({ timeout: 30000 });
  async function apply(name: string) {
    const response = page.waitForResponse((r) => r.url().endsWith("/v1/transform"));
    await button(name).click();
    const result = await response;
    expect(result.ok()).toBeTruthy();
    await expect(button("Stop")).toBeVisible();
    return result.json();
  }
  await apply("G major");
  await button("AI Polish").click();
  await apply("Phrygian Dominant");
  await button("Instant Transpose").click();
  await apply("Whole Tone");
  await page.getByRole("slider", { name: "Dark to bright" }).press("End");
  await expect(lab).toContainText("lydian");
  await apply("5/4");
  await button("AI Re-Groove").click();
  const result = await apply("7/8");
  await expect(lab).toContainText("7/8");
  await page.getByTitle("Undo mutation").click();
  await expect(lab).toContainText("5/4");
  await page.getByTitle("Redo mutation").click();
  await button("Compare Original").click();
  await expect(lab).toContainText("D dorian");
  await button("Return to edit").click();
  await expect(lab).toContainText("G lydian");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: /Export \.mid/i }).click();
  expect((await download).suggestedFilename()).toContain(result.candidate.generation_id);
});
