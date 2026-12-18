import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    if (!window.sessionStorage.getItem("mars-test-initialized")) {
      window.localStorage.clear();
      window.sessionStorage.setItem("mars-test-initialized", "1");
    }
  });
  await page.route("**/api/status", (route) =>
    route.fulfill({ json: { status: "ok", service: "mars-api" } }),
  );
});

test("shows the exact 503 message and allows retry", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/chat", async (route) => {
    calls += 1;
    if (calls === 1) return route.fulfill({ status: 503, json: { error: "busy" } });
    return route.fulfill({ json: { answer: "Back online." } });
  });
  await page.goto("/");
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Hello");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByTestId("chat-error")).toContainText("M.A.R.S. is busy right now. Please try again.");
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText("Back online.")).toBeVisible();
});

test("uses Retry-After for the 429 countdown and retry lockout", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/chat", async (route) => {
    calls += 1;
    if (calls === 1) return route.fulfill({
      status: 429, headers: { "Retry-After": "2" }, json: { error: "limited" },
    });
    return route.fulfill({ json: { answer: "Request accepted." } });
  });
  await page.goto("/");
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Try this");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByTestId("chat-error")).toContainText(
    "Chat rate limit reached. Please wait before sending another message.",
  );
  await expect(page.getByTestId("retry-countdown")).toBeVisible();
  await expect(page.getByRole("button", { name: "Wait" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Retry" })).toBeEnabled({ timeout: 5000 });
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText("Request accepted.")).toBeVisible();
});

test("shows a clear network failure with a working retry action", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/chat", async (route) => {
    calls += 1;
    if (calls === 1) return route.fulfill({ status: 502, json: { error: "upstream failed" } });
    return route.fulfill({ json: { answer: "Recovered." } });
  });
  await page.goto("/");
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Check connection");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByTestId("chat-error")).toContainText("M.A.R.S. couldn't reach the service");
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText("Recovered.")).toBeVisible();
});

test("keeps a search-unavailable answer exactly as returned by the model", async ({ page }) => {
  const answer = "I couldn't verify live sources just now. Here's what I can explain from my existing knowledge.";
  await page.route("**/api/chat", (route) => route.fulfill({ json: { answer } }));
  await page.goto("/");
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Research this");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText(answer)).toBeVisible();
  await expect(page.getByTestId("chat-error")).toHaveCount(0);
});

test("shows the thinking state while a response is pending", async ({ page }) => {
  await page.route("**/api/chat", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 500));
    await route.fulfill({ json: { answer: "Finished." } });
  });
  await page.goto("/");
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Think");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByRole("status", { name: "M.A.R.S. is thinking" })).toBeVisible();
  await expect(page.getByText("Finished.")).toBeVisible();
});

test("fits a 360px viewport and supports both themes", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 });
  await page.goto("/");
  const root = page.locator("html");
  const dark = await root.evaluate((element) => getComputedStyle(element).getPropertyValue("--bg").trim());
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await expect(root).toHaveAttribute("data-theme", "light");
  const light = await root.evaluate((element) => getComputedStyle(element).getPropertyValue("--bg").trim());
  expect(light).not.toBe(dark);
  const dimensions = await page.evaluate(() => {
    const composer = document.querySelector(".composer");
    const topbar = document.querySelector(".topbar");
    return {
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
      composerScrollWidth: composer?.scrollWidth || 0,
      composerClientWidth: composer?.clientWidth || 0,
      topbarScrollWidth: topbar?.scrollWidth || 0,
      topbarClientWidth: topbar?.clientWidth || 0,
    };
  });
  expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.clientWidth);
  expect(dimensions.composerScrollWidth).toBeLessThanOrEqual(dimensions.composerClientWidth);
  expect(dimensions.topbarScrollWidth).toBeLessThanOrEqual(dimensions.topbarClientWidth);
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await expect(root).toHaveAttribute("data-theme", "dark");
});

test("Standard and Dev modes send different modes and explain the difference", async ({ page }) => {
  const sentModes: string[] = [];
  await page.route("**/api/chat", async (route) => {
    const payload = route.request().postDataJSON() as { mode?: string };
    sentModes.push(payload.mode || "");
    await route.fulfill({ json: { answer: payload.mode === "dev" ? "Technical answer." : "Simple answer." } });
  });
  await page.goto("/");
  await expect(page.getByText("Clear, approachable answers with useful context.")).toBeVisible();
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Explain APIs");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText("Simple answer.")).toBeVisible();

  await page.getByRole("button", { name: "Dev", exact: true }).click();
  await expect(page.getByText("Technical depth for code, architecture, debugging and trade-offs.")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Message M.A.R.S." })).toHaveAttribute("placeholder", "Ask a technical question…");
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Explain API authentication");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText("Technical answer.")).toBeVisible();
  expect(sentModes).toEqual(["standard", "dev"]);
});

test("light theme applies real light surfaces and persists after reload", async ({ page }) => {
  await page.goto("/");
  const app = page.locator(".mars-app");
  const before = await app.evaluate((element) => getComputedStyle(element).backgroundColor);
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  const after = await app.evaluate((element) => getComputedStyle(element).backgroundColor);
  expect(after).not.toBe(before);
  expect(after).toBe("rgb(245, 246, 248)");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  const afterReload = await app.evaluate((element) => getComputedStyle(element).backgroundColor);
  expect(afterReload).toBe("rgb(245, 246, 248)");
});
