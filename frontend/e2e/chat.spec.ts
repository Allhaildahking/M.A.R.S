import { expect, test, type Page, type Route } from "@playwright/test";

const ownerA = { id: "11111111-1111-4111-8111-111111111111", email: "owner@example.com" };
const ownerB = { id: "22222222-2222-4222-8222-222222222222", email: "other@example.com" };

async function json(route: Route, body: unknown, status = 200) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

test.beforeEach(async ({ page, request }) => {
  await page.addInitScript(() => {
    if (window.sessionStorage.getItem("mars.e2e.initialized") !== "1") {
      window.localStorage.clear();
      window.sessionStorage.setItem("mars.e2e.initialized", "1");
    }
  });
  await request.post("http://127.0.0.1:4011/__reset");
});

async function authenticate(page: Page, mode: "signin" | "signup" = "signin", email = ownerA.email) {
  if (mode === "signup") {
    await page.getByRole("button", { name: /New to M.A.R.S./ }).click();
  }
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("a-strong-test-password");
  await page.getByRole("button", { name: mode === "signup" ? "Create account" : "Sign in" }).click();
  await expect(page.getByRole("textbox", { name: "Message M.A.R.S." })).toBeVisible();
}

test("signs up, sends, persists, restores and deletes a conversation", async ({ page }) => {
  await page.goto("/");
  await authenticate(page, "signup");

  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Remember the dark interface");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText("The dark interface is saved.")).toBeVisible();
  await expect(page.locator(".history-open").filter({ hasText: "Remember the dark interface" })).toBeVisible();

  await page.getByRole("button", { name: "New chat" }).first().click();
  await expect(page.getByText("What are we working on?")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("textbox", { name: "Message M.A.R.S." })).toBeVisible();
  await page.locator(".history-open").filter({ hasText: "Remember the dark interface" }).click();
  await expect(page.getByText("The dark interface is saved.")).toBeVisible();

  await page.getByRole("button", { name: "Delete Remember the dark interface" }).click();
  await expect(page.locator(".history-open").filter({ hasText: "Remember the dark interface" })).toHaveCount(0);
});

test("renders assistant Markdown as formatted content", async ({ page }) => {
  await page.route("**/api/chat", (route) => route.fulfill({
    json: { answer: "# Research findings\n\nThe **verified result** is ready.\n\n- First point\n- Second point" },
  }));
  await page.goto("/");
  await authenticate(page);
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Summarize the findings");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByRole("heading", { name: "Research findings" })).toBeVisible();
  await expect(page.locator(".message.assistant strong")).toHaveText("verified result");
  await expect(page.locator(".message.assistant ul li")).toHaveCount(2);
});

test("keeps the composer fixed while a long transcript scrolls", async ({ page }) => {
  const longAnswer = Array.from({ length: 42 }, (_, index) => `Paragraph ${index + 1}: ${"Long transcript content. ".repeat(18)}`).join("\n\n");
  await page.route("**/api/chat", (route) => route.fulfill({ json: { answer: longAnswer } }));
  await page.goto("/");
  await authenticate(page);
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Create a long response");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText("Paragraph 42:", { exact: false })).toBeVisible();
  const transcript = page.locator(".conversation");
  const composer = page.locator(".composer-wrap");
  const before = await composer.boundingBox();
  const metrics = await transcript.evaluate((element) => {
    element.scrollTop = 0;
    return { scrollHeight: element.scrollHeight, clientHeight: element.clientHeight };
  });
  const after = await composer.boundingBox();
  expect(metrics.scrollHeight).toBeGreaterThan(metrics.clientHeight);
  expect(Math.abs((after?.y ?? 0) - (before?.y ?? 0))).toBeLessThan(2);
});

test("keeps a delayed reply in the conversation that started the request", async ({ page }) => {
  await page.goto("/");
  await authenticate(page);
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("First chat request");
  await page.getByRole("button", { name: "Send message" }).click();
  await page.getByRole("button", { name: "New chat" }).first().click();
  await expect(page.getByText("What are we working on?")).toBeVisible();
  await page.locator(".history-open").filter({ hasText: "First chat request" }).click();
  await expect(page.getByText("Reply belongs to the first chat.")).toBeVisible();
});

test("isolates saved conversations between two authenticated users", async ({ page }) => {
  await page.goto("/");
  await authenticate(page);
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("First account private chat");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText("Private to the first account.")).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await authenticate(page, "signin", ownerB.email);
  await expect(page.locator(".history-open").filter({ hasText: "First account private chat" })).toHaveCount(0);
});
