import { expect, test } from "@playwright/test";

test("circle focus stays on the selected arc without a rectangular outline", async ({ page }) => {
  await page.goto("/");
  const major = page.getByRole("button", { name: "F major", exact: true });
  await major.locator("text").click();
  await expect(major).toBeFocused();
  await expect(major).toHaveCSS("outline-style", "none");
  await expect(major).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("Tab");
  const minor = page.getByRole("button", { name: "D minor", exact: true });
  await expect(minor).toBeFocused();
  await expect(minor).toHaveCSS("outline-style", "none");
  await expect(minor.locator("path")).toHaveCSS("stroke", "rgb(103, 232, 249)");
  await page.keyboard.press("Enter");
  await expect(page.locator(".lab summary")).toContainText("D aeolian");
});
