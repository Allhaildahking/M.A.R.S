import { expect, test, type Page, type Route } from "@playwright/test";

const ownerA = { id: "11111111-1111-4111-8111-111111111111", email: "owner@example.com" };
const ownerB = { id: "22222222-2222-4222-8222-222222222222", email: "other@example.com" };

async function json(route: Route, body: unknown, status = 200) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

test.beforeEach(async ({ page }) => {
  let activeUser = ownerA;
  let conversations: Array<{ id: string; owner_id: string; title: string; updated_at: string }> = [];
  let messages: Array<{ id: string; conversation_id: string; role: "user" | "assistant"; content: string; created_at: string }> = [];
  let sequence = 0;

  await page.addInitScript(() => {
    if (window.sessionStorage.getItem("mars.e2e.initialized") !== "1") {
      window.localStorage.clear();
      window.sessionStorage.setItem("mars.e2e.initialized", "1");
    }
  });
  await page.route("**/api/health", (route) =>
    route.fulfill({ json: { status: "ok", service: "mars-api" } }),
  );
  const makeUser = (email: string) => {
    activeUser = email === ownerB.email ? ownerB : ownerA;
    return {
      ...activeUser, aud: "authenticated", role: "authenticated",
      app_metadata: { provider: "email", providers: ["email"] },
      user_metadata: {}, created_at: "2026-12-12T00:00:00.000Z",
      email_confirmed_at: "2026-12-12T00:00:00.000Z",
    };
  };
  const makeSession = (email: string) => ({
    access_token: "mock-access-token", token_type: "bearer", expires_in: 3600,
    expires_at: Math.floor(Date.now() / 1000) + 3600,
    refresh_token: "mock-refresh-token", user: makeUser(email),
  });
  await page.route("**/auth/v1/token*", async (route) => {
    const body = route.request().postDataJSON() as { email: string };
    await json(route, makeSession(body.email));
  });
  await page.route("**/auth/v1/signup", async (route) => {
    const body = route.request().postDataJSON() as { email: string };
    await json(route, makeSession(body.email), 200);
  });
  await page.route("**/auth/v1/user**", async (route) => {
    await json(route, makeUser(activeUser.email));
  });
  await page.route("**/auth/v1/logout**", async (route) => {
    await route.fulfill({ status: 204, body: "" });
  });
  await page.route("**/rest/v1/chat_conversations**", async (route) => {
    const request = route.request();
    const method = request.method();
    const url = new URL(request.url());
    if (method === "GET") {
      const idFilter = url.searchParams.get("id")?.replace("eq.", "");
      const owned = conversations
        .filter((row) => row.owner_id === activeUser.id && (!idFilter || row.id === idFilter))
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
      await json(route, owned);
      return;
    }
    if (method === "POST") {
      const payload = request.postDataJSON() as { title?: string } | Array<{ title?: string }>;
      const item = Array.isArray(payload) ? payload[0] : payload;
      const row = {
        id: `00000000-0000-4000-8000-${String(++sequence).padStart(12, "0")}`,
        owner_id: activeUser.id, title: item.title || "New chat", updated_at: new Date().toISOString(),
      };
      conversations.push(row);
      const accept = request.headers()["accept"] || "";
      await json(route, accept.includes("vnd.pgrst.object") ? row : [row], 201);
      return;
    }
    if (method === "PATCH") {
      const id = url.searchParams.get("id")?.replace("eq.", "");
      const patch = request.postDataJSON() as Partial<(typeof conversations)[number]>;
      conversations = conversations.map((row) => row.id === id && row.owner_id === activeUser.id ? { ...row, ...patch } : row);
      await route.fulfill({ status: 204, body: "" });
      return;
    }
    if (method === "DELETE") {
      const id = url.searchParams.get("id")?.replace("eq.", "");
      const owned = conversations.find((row) => row.id === id && row.owner_id === activeUser.id);
      if (owned) {
        conversations = conversations.filter((row) => row.id !== id);
        messages = messages.filter((row) => row.conversation_id !== id);
      }
      await route.fulfill({ status: 204, body: "" });
      return;
    }
    await json(route, { message: "Unsupported method" }, 405);
  });
  await page.route("**/rest/v1/chat_messages**", async (route) => {
    const request = route.request();
    if (request.method() === "GET") {
      const ownedIds = new Set(conversations.filter((row) => row.owner_id === activeUser.id).map((row) => row.id));
      await json(route, messages.filter((row) => ownedIds.has(row.conversation_id)));
      return;
    }
    if (request.method() === "POST") {
      const payload = request.postDataJSON() as { conversation_id: string; role: "user" | "assistant"; content: string } | Array<{ conversation_id: string; role: "user" | "assistant"; content: string }>;
      const items = Array.isArray(payload) ? payload : [payload];
      const saved = items.map((item) => ({
        ...item, id: `message-${++sequence}`, created_at: new Date().toISOString(),
      }));
      messages.push(...saved);
      const accept = request.headers()["accept"] || "";
      await json(route, accept.includes("vnd.pgrst.object") ? saved[0] : saved, 201);
      return;
    }
    await route.fulfill({ status: 204, body: "" });
  });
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
  await page.route("**/api/chat", (route) =>
    route.fulfill({ json: { answer: "The dark interface is saved." } }),
  );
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
  await page.route("**/api/chat", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 400));
    await route.fulfill({ json: { answer: "Reply belongs to the first chat." } });
  });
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
  await page.route("**/api/chat", (route) => route.fulfill({ json: { answer: "Private to the first account." } }));
  await page.goto("/");
  await authenticate(page);
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("First account private chat");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText("Private to the first account.")).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await authenticate(page, "signin", ownerB.email);
  await expect(page.locator(".history-open").filter({ hasText: "First account private chat" })).toHaveCount(0);
});


test("chat proxy verifies Supabase identity and conversation ownership before FastAPI", async ({ page }) => {
  let upstreamCalled = false;
  await page.route("https://api.example.test/v1/chat", async (route) => {
    upstreamCalled = true;
    const headers = route.request().headers();
    expect(headers.authorization).toBe("Bearer playwright-test-token");
    expect(headers["x-mars-authenticated-user"]).toBe(ownerA.id);
    expect(headers["x-mars-session"]).toBeTruthy();
    await route.fulfill({ json: { answer: "Verified through the authenticated proxy." } });
  });
  await page.goto("/");
  await authenticate(page);
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Check the authenticated proxy");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText("Verified through the authenticated proxy.")).toBeVisible();
  expect(upstreamCalled).toBe(true);
});
