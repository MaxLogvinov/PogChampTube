import { expect, test } from "@playwright/test";

import { registerViaUi, uniqueHandle, uploadViaUi } from "./helpers";

// VIS-03, MED-02: a private video and its media are a 404 for strangers, visible to the
// owner and to accounts on the allowlist.
test("private video: stranger gets 404, allowlisted friend can watch", async ({ browser }) => {
  const owner = await browser.newPage();
  const ownerHandle = uniqueHandle("own");
  await registerViaUi(owner, ownerHandle);

  const friend = await browser.newPage();
  const friendHandle = uniqueHandle("frd");
  await registerViaUi(friend, friendHandle);

  const id = await uploadViaUi(owner, `Приватное ${ownerHandle}`, "Ограниченный доступ");
  // Allowlist (still on the upload page).
  await owner.getByPlaceholder("@идентификатор канала").fill(`@${friendHandle}`);
  await owner.getByRole("button", { name: "Добавить" }).click();
  await expect(owner.getByText(`@${friendHandle}`)).toBeVisible();

  // The owner sees the player; remember the media URLs the page uses.
  await owner.goto(`/watch?v=${id}`);
  await expect(owner.locator("video")).toBeVisible();
  const master = `/media/v/${id}/master.m3u8`;
  expect((await owner.request.get(master)).status()).toBe(200);

  // A stranger (fresh context, signed out): page and every media file are 404.
  const stranger = await browser.newContext({ ignoreHTTPSErrors: true });
  const strangerPage = await stranger.newPage();
  await strangerPage.goto(`/watch?v=${id}`);
  await expect(strangerPage.getByRole("heading", { name: "Страница не найдена" })).toBeVisible();
  for (const path of [master, `/media/v/${id}/360p/index.m3u8`, `/media/v/${id}/thumb.jpg`]) {
    expect((await stranger.request.get(path)).status(), path).toBe(404);
  }
  await stranger.close();

  // The allowlisted friend can watch.
  await friend.goto(`/watch?v=${id}`);
  await expect(friend.getByRole("heading", { level: 1, name: `Приватное ${ownerHandle}` })).toBeVisible();
  expect((await friend.request.get(master)).status()).toBe(200);
});
