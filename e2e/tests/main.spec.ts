import { expect, test } from "@playwright/test";

import { registerViaUi, uniqueHandle, uploadViaUi } from "./helpers";

// The main acceptance scenario: register → upload → watch → like and comment.
test("register, upload, watch, like and comment", async ({ page }) => {
  const dialogs: string[] = [];
  page.on("dialog", (d) => {
    dialogs.push(d.message());
    void d.dismiss();
  });

  const handle = uniqueHandle("e2e");
  await registerViaUi(page, handle);

  // SEC-02: markup in a title is shown as text, never executed.
  const title = `E2E <img src=x onerror=alert(1)> ${handle}`;
  const id = await uploadViaUi(page, title);

  await page.goto(`/watch?v=${id}`);
  await expect(
    page.getByRole("heading", { level: 1, name: title }),
  ).toBeVisible();

  // MED-09: hls.js loads the stream and the video actually plays.
  const video = page.locator("video");
  await expect(video).toBeVisible();
  await video.evaluate((v: HTMLVideoElement) => {
    v.muted = true;
    return v.play();
  });
  await expect
    .poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime), {
      timeout: 30_000,
    })
    .toBeGreaterThan(0.5);

  // SOC-01: like, counter updates.
  const like = page.getByRole("button", { name: /^Нравится/ });
  await like.click();
  await expect(like).toHaveAttribute("aria-pressed", "true");
  await expect(like).toHaveAccessibleName("Нравится, 1");

  // CMT-01: comment appears with the author; SEC-02 for comments.
  const body = `Отличное видео <script>alert(2)</script> ${handle}`;
  await page.getByLabel("Комментарий").fill(body);
  await page.getByRole("button", { name: "Оставить комментарий" }).click();
  await expect(page.getByText(body)).toBeVisible();

  // Survives a reload: it really is stored.
  await page.reload();
  await expect(page.getByText(body)).toBeVisible();
  await expect(page.getByRole("button", { name: /^Нравится/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(dialogs).toEqual([]);
});
