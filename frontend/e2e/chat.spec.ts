import { expect, test, type Page } from "@playwright/test";

const ownerA = "owner@example.com";
const ownerB = "other@example.com";

test.beforeEach(async ({ page, request }) => {
  await page.addInitScript(() => {
    if (window.sessionStorage.getItem("mars.e2e.initialized") !== "1") {
      window.localStorage.clear();
      window.sessionStorage.setItem("mars.e2e.initialized", "1");
    }
  });
  await request.post("http://127.0.0.1:4011/__reset");
});

async function authenticate(page: Page, mode: "signin" | "signup" = "signup", email = ownerA) {
  if (mode === "signup") await page.getByRole("button", { name: /New to M.A.R.S./ }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("a-strong-test-password");
  await page.getByRole("button", { name: mode === "signup" ? "Create account" : "Sign in" }).click();
  await expect.poll(async () => {
    if (await page.locator(".mars-app").count()) return "ready";
    const error = await page.locator(".auth-error, .auth-error-banner").first().textContent().catch(() => null);
    if (error) return `blocked: ${error}`;
    return (await page.locator("body").innerText()).slice(0, 300);
  }, { timeout: 12_000 }).toBe("ready");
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
  await page.goto("/");
  await authenticate(page);
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Summarize the findings");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByRole("heading", { name: "Research findings" })).toBeVisible();
  await expect(page.locator(".message.assistant strong")).toHaveText("verified result");
  await expect(page.locator(".message.assistant ul li")).toHaveCount(2);
});

test("keeps the composer fixed while a long transcript scrolls", async ({ page }) => {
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
  await authenticate(page, "signup", ownerB);
  await expect(page.locator(".history-open").filter({ hasText: "First account private chat" })).toHaveCount(0);
});

test("signs back in with an existing account", async ({ page }) => {
  await page.goto("/");
  await authenticate(page, "signup");
  await page.getByRole("button", { name: "Sign out" }).click();
  await authenticate(page, "signin", ownerA);
  await expect(page.getByRole("textbox", { name: "Message M.A.R.S." })).toBeVisible();
});
