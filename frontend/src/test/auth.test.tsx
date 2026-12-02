import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { safeNext } from "../pages/safeNext";
import { ME, anonymous, mockApi, renderApp } from "./utils";

describe("safeNext (open redirect protection)", () => {
  it.each([
    [null, "/"],
    ["/watch?v=1", "/watch?v=1"],
    ["//evil.example", "/"],
    ["/\\evil.example", "/"],
    ["https://evil.example", "/"],
    ["javascript:alert(1)", "/"],
    ["/login", "/"],
    ["/\t/evil.example", "/"],
    ["/\n/evil.example", "/"],
  ])("%s -> %s", (raw, expected) => {
    expect(safeNext(raw)).toBe(expected);
  });
});

describe("header", () => {
  it("shows a sign-in link to anonymous visitors", async () => {
    mockApi(anonymous);
    renderApp("/");
    expect(await screen.findByRole("link", { name: /Войти/ })).toHaveAttribute(
      "href",
      "/login?next=%2F",
    );
    expect(screen.queryByRole("link", { name: /Создать/ })).not.toBeInTheDocument();
  });

  it("shows create and account buttons to a signed-in user", async () => {
    mockApi((url) => (url.endsWith("/auth/me") ? { status: 200, body: ME } : { status: 404 }));
    renderApp("/");
    expect(await screen.findByRole("link", { name: /Создать/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Аккаунт" })).toBeInTheDocument();
  });
});

describe("login page", () => {
  it("sends credentials with the CSRF header and redirects to a safe next", async () => {
    let signedIn = false;
    const calls = mockApi((url) => {
      if (url.endsWith("/auth/login")) {
        signedIn = true;
        return { status: 200, body: ME };
      }
      if (url.endsWith("/auth/me"))
        return signedIn ? { status: 200, body: ME } : anonymous(url, {});
      return { status: 404 };
    });
    renderApp("/login?next=%2Fstudio");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Электронная почта"), "alice@example.com");
    await user.type(screen.getByLabelText("Пароль"), "correct horse battery");
    await user.click(screen.getByRole("button", { name: "Войти" }));

    await screen.findByRole("heading", { name: "Контент на канале" });
    const login = calls.find((c) => c.url.endsWith("/auth/login"))!;
    expect(login.init.method).toBe("POST");
    expect((login.init.headers as Record<string, string>)["X-Requested-With"]).toBe(
      "XMLHttpRequest",
    );
    expect(login.init.credentials).toBe("same-origin");
  });

  it("shows one generic message for wrong credentials", async () => {
    mockApi((url) =>
      url.endsWith("/auth/login")
        ? { status: 401, body: { error: { code: "invalid_credentials", message: "x" } } }
        : anonymous(url, {}),
    );
    renderApp("/login");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Электронная почта"), "a@b.co");
    await user.type(screen.getByLabelText("Пароль"), "wrong password");
    await user.click(screen.getByRole("button", { name: "Войти" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Неверный адрес электронной почты или пароль.",
    );
  });
});

describe("register page", () => {
  it("validates on the client before calling the API", async () => {
    const calls = mockApi(anonymous);
    renderApp("/register");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Создать" }));
    expect(screen.getByText("Минимум 8 символов.")).toBeInTheDocument();
    expect(screen.getByText("3–30 символов: латинские буквы, цифры и _.")).toBeInTheDocument();
    expect(calls.some((c) => c.url.endsWith("/auth/register"))).toBe(false);
  });

  it("maps handle_taken to the handle field", async () => {
    mockApi((url) =>
      url.endsWith("/auth/register")
        ? { status: 409, body: { error: { code: "handle_taken", message: "x" } } }
        : anonymous(url, {}),
    );
    renderApp("/register");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Электронная почта"), "bob@example.com");
    await user.type(screen.getByLabelText("Пароль"), "correct horse battery");
    await user.type(screen.getByLabelText("Идентификатор канала"), "alice");
    await user.type(screen.getByLabelText("Название канала"), "Bob");
    await user.click(screen.getByRole("button", { name: "Создать" }));
    await waitFor(() =>
      expect(screen.getByText("Этот идентификатор уже занят.")).toBeInTheDocument(),
    );
  });
});
