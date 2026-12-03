import { expect, test } from "@playwright/test";

import { registerViaUi, uniqueHandle, uploadViaUi } from "./helpers";

// VIS-03, MED-02: a private video and its media are a 404 for strangers, visible to the
// owner and to accounts on the allowlist.
test("private video: stranger gets 404, allowlisted friend can watch", async ({
  browser,
}) => {
  // Three independent sessions; contexts inherit baseURL/ignoreHTTPSErrors from the config.
  const ownerCtx = await browser.newContext();
  const friendCtx = await browser.newContext();
  const stranger = await browser.newContext();
  try {
    const owner = await ownerCtx.newPage();
    const ownerHandle = uniqueHandle("own");
    await registerViaUi(owner, ownerHandle);

    const friend = await friendCtx.newPage();
    const friendHandle = uniqueHandle("frd");
    await registerViaUi(friend, friendHandle);

    const id = await uploadViaUi(
      owner,
      `Приватное ${ownerHandle}`,
      "Ограниченный доступ",
    );
    // Allowlist (still on the upload page).
    await owner
      .getByPlaceholder("@идентификатор канала")
      .fill(`@${friendHandle}`);
    await owner.getByRole("button", { name: "Добавить" }).click();
    await expect(owner.getByText(`@${friendHandle}`)).toBeVisible();

    // The owner sees the player.
    await owner.goto(`/watch?v=${id}`);
    await expect(owner.locator("video")).toBeVisible();
    const master = `/media/v/${id}/master.m3u8`;
    const paths = [
      master,
      `/media/v/${id}/360p/index.m3u8`,
      `/media/v/${id}/thumb.jpg`,
    ];

    // A stranger (signed out): the page and every media file are 404. Each path is first
    // checked to exist for the owner, so a 404 cannot pass just because the path is wrong.
    const strangerPage = await stranger.newPage();
    await strangerPage.goto(`/watch?v=${id}`);
    await expect(
      strangerPage.getByRole("heading", { name: "Страница не найдена" }),
    ).toBeVisible();
    for (const path of paths) {
      expect((await ownerCtx.request.get(path)).status(), `owner ${path}`).toBe(
        200,
      );
      expect(
        (await stranger.request.get(path)).status(),
        `stranger ${path}`,
      ).toBe(404);
    }

    // The allowlisted friend can watch.
    await friend.goto(`/watch?v=${id}`);
    await expect(
      friend.getByRole("heading", {
        level: 1,
        name: `Приватное ${ownerHandle}`,
      }),
    ).toBeVisible();
    expect((await friendCtx.request.get(master)).status()).toBe(200);
  } finally {
    await Promise.all([ownerCtx.close(), friendCtx.close(), stranger.close()]);
  }
});
