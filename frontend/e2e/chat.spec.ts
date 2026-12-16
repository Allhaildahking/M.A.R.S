import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    if (window.sessionStorage.getItem("mars.e2e.initialized") !== "1") {
      window.localStorage.clear();
      window.sessionStorage.setItem("mars.e2e.initialized", "1");
    }
  });
  await page.route("**/api/health", (route) =>
    route.fulfill({ json: { status: "ok", service: "mars-api" } }),
  );
});

test("sends a message, restores chat history, reopens and deletes a chat", async ({ page }) => {
  await page.route("**/api/chat", (route) =>
    route.fulfill({ json: { answer: "The dark interface is saved.", conversation_id: "ignored" } }),
  );
  await page.goto("/");

  const composer = page.getByRole("textbox", { name: "Message M.A.R.S." });
  await composer.fill("Remember the dark interface");
  await page.getByRole("button", { name: "Send message" }).click();

  await expect(page.getByText("The dark interface is saved.")).toBeVisible();
  const savedChat = page.locator(".history-open").filter({ hasText: "Remember the dark interface" });
  await expect(savedChat).toBeVisible();

  await page.getByRole("button", { name: "New chat" }).first().click();
  await expect(page.getByRole("textbox", { name: "Message M.A.R.S." })).toBeEmpty();
  await expect(page.getByText("What are we working on?")).toBeVisible();

  await page.reload();
  await page.locator(".history-open").filter({ hasText: "Remember the dark interface" }).click();
  await expect(page.getByText("The dark interface is saved.")).toBeVisible();

  await page.getByRole("button", { name: "Delete Remember the dark interface" }).click();
  await expect(page.locator(".history-open").filter({ hasText: "Remember the dark interface" })).toHaveCount(0);
});

test("renders assistant Markdown as formatted content", async ({ page }) => {
  await page.route("**/api/chat", (route) =>
    route.fulfill({
      json: {
        answer: "# Research findings\n\nThe **verified result** is ready.\n\n- First point\n- Second point",
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Summarize the findings");
  await page.getByRole("button", { name: "Send message" }).click();

  await expect(page.getByRole("heading", { name: "Research findings" })).toBeVisible();
  await expect(page.locator(".message.assistant strong")).toHaveText("verified result");
  await expect(page.locator(".message.assistant ul li")).toHaveCount(2);
});

test("keeps the composer fixed while the transcript scrolls", async ({ page }) => {
  await page.goto("/");
  await page.evaluate(() => {
    const messages = Array.from({ length: 48 }, (_, index) => ({
      role: index % 2 === 0 ? "user" : "assistant",
      content: `Long history message ${index}. ${"Additional transcript content. ".repeat(12)}`,
    }));
    window.localStorage.setItem("mars.chats.v2", JSON.stringify([
      { id: "long-chat", title: "Long conversation", messages, updatedAt: Date.now() },
    ]));
    window.localStorage.setItem("mars.currentChatId.v2", "long-chat");
  });
  await page.reload();
  const transcript = page.locator(".conversation");
  const composer = page.locator(".composer-wrap");
  await expect(page.getByText("Long history message 47.", { exact: false })).toBeVisible();

  const before = await composer.boundingBox();
  const scrollMetrics = await transcript.evaluate((element) => {
    element.scrollTop = 0;
    return { scrollHeight: element.scrollHeight, clientHeight: element.clientHeight };
  });
  const after = await composer.boundingBox();

  expect(scrollMetrics.scrollHeight).toBeGreaterThan(scrollMetrics.clientHeight);
  expect(before).not.toBeNull();
  expect(after).not.toBeNull();
  expect(Math.abs((after?.y ?? 0) - (before?.y ?? 0))).toBeLessThan(2);
});

test("keeps a delayed reply in the chat that started the request", async ({ page }) => {
  await page.route("**/api/chat", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 400));
    await route.fulfill({ json: { answer: "Reply belongs to the first chat." } });
  });
  await page.goto("/");
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("First chat request");
  await page.getByRole("button", { name: "Send message" }).click();
  await page.getByRole("button", { name: "New chat" }).first().click();

  await expect(page.getByText("What are we working on?")).toBeVisible();
  await page.locator(".history-open").filter({ hasText: "First chat request" }).click();
  await expect(page.getByText("Reply belongs to the first chat.")).toBeVisible();
});


test("shows the real phone-call action only when voice is configured", async ({ page }) => {
  await page.route("**/api/voice/health", (route) =>
    route.fulfill({
      json: {
        ok: true,
        service: "mars-voice",
        ready: true,
        twilio_auth_token_configured: true,
        public_base_url_valid: true,
        phone_number_configured: true,
        phone_number: "+14155550123",
        memory_configured: true,
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Call" }).click();
  await expect(page.getByRole("dialog", { name: "Talk to M.A.R.S." })).toBeVisible();
  await expect(page.getByText("+14155550123")).toBeVisible();
  await expect(page.getByRole("link", { name: "Call M.A.R.S." })).toHaveAttribute("href", "tel:+14155550123");
});


test("voice dialog receives keyboard focus and closes with Escape", async ({ page }) => {
  await page.route("**/api/voice/health", (route) =>
    route.fulfill({ json: { ready: false, phone_number: null } }),
  );
  await page.goto("/");
  const callButton = page.getByRole("button", { name: "Call" });
  await callButton.click();
  const closeButton = page.getByRole("button", { name: "Close voice details" });
  await expect(closeButton).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Talk to M.A.R.S." })).toHaveCount(0);
  await expect(callButton).toBeFocused();
});

test("keeps keyboard focus inside the active voice dialog", async ({ page }) => {
  await page.route("**/api/voice/health", (route) =>
    route.fulfill({
      json: { ready: true, phone_number: "+14155550123" },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Call" }).click();
  const close = page.getByRole("button", { name: "Close voice details" });
  const call = page.getByRole("link", { name: "Call M.A.R.S." });
  await expect(close).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(call).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(close).toBeFocused();
});

test("explains missing phone configuration without showing a fake call link", async ({ page }) => {
  await page.route("**/api/voice/health", (route) =>
    route.fulfill({
      json: {
        ok: true,
        service: "mars-voice",
        ready: false,
        twilio_auth_token_configured: true,
        public_base_url_valid: true,
        phone_number_configured: false,
        phone_number: null,
        memory_configured: false,
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Call" }).click();
  await expect(page.getByRole("dialog", { name: "Talk to M.A.R.S." })).toBeVisible();
  await expect(page.getByText("Verified Twilio phone number")).toBeVisible();
  await expect(page.getByRole("link", { name: "Call M.A.R.S." })).toHaveCount(0);
});



test("shows the backend busy message when Gemini is unavailable", async ({ page }) => {
  await page.route("**/api/chat", (route) =>
    route.fulfill({
      status: 503,
      json: { error: "M.A.R.S. is busy right now. Please try again." },
    }),
  );
  await page.goto("/");
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Hi");
  await page.getByRole("button", { name: "Send message" }).click();

  await expect(
    page.getByText("M.A.R.S. is busy right now. Please try again.", { exact: true }),
  ).toBeVisible();
});
