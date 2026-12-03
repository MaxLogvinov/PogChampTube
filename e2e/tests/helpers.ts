import { type APIRequestContext, type Page, expect } from "@playwright/test";

export const SAMPLE = "fixtures/sample.mp4"; // relative to e2e/, where the runner starts
// Random per run: accounts the tests leave behind never have a known password.
export const PASSWORD = `e2e-${crypto.randomUUID()}`;

/** A unique handle per run: tests never collide with each other or with demo data. */
export const uniqueHandle = (prefix: string) =>
  `${prefix}_${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`.slice(
    0,
    30,
  );

export async function registerViaUi(page: Page, handle: string) {
  await page.goto("/register");
  await page.getByLabel("Электронная почта").fill(`${handle}@example.com`);
  await page.getByLabel("Пароль").fill(PASSWORD);
  await page.getByLabel("Идентификатор канала").fill(handle);
  await page.getByLabel("Название канала").fill(`Канал ${handle}`);
  await page.getByRole("button", { name: "Создать" }).click();
  await expect(page.getByRole("button", { name: "Аккаунт" })).toBeVisible();
}

/** Upload the sample through the UI and wait until the worker has processed it. */
export async function uploadViaUi(
  page: Page,
  title: string,
  visibility: "Открытый доступ" | "Ограниченный доступ" = "Открытый доступ",
): Promise<string> {
  await page.goto("/upload");
  await page.getByLabel("Выбрать видеофайл").setInputFiles(SAMPLE);
  // UI-05: statuses change without a reload.
  await expect(
    page.getByText(/Загрузка…|Загружено|Обработка|готово/),
  ).toBeVisible();
  await page.getByLabel("Название (обязательно)").fill(title);
  await page.getByText(visibility, { exact: true }).click();
  await page.getByRole("button", { name: "Сохранить" }).click();
  await expect(page.getByText("Сохранено")).toBeVisible();
  await expect(
    page.getByText("Видео обработано и готово к просмотру"),
  ).toBeVisible({
    timeout: 150_000,
  });
  const href = await page
    .getByRole("link", { name: "Смотреть видео" })
    .getAttribute("href");
  const id = new URL(href!, "https://x").searchParams.get("v");
  expect(id).toBeTruthy();
  return id!;
}

/** What the SPA sends on every API call (CSRF, ADR-0006). */
export async function apiGet(request: APIRequestContext, path: string) {
  return request.get(path, {
    headers: { "X-Requested-With": "XMLHttpRequest" },
  });
}
