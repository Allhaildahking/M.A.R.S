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

test("voice input uses the current chat and spoken replies read the model answer", async ({ page }) => {
  await page.addInitScript(() => {
    class MockRecognition {
      lang = "";
      interimResults = false;
      continuous = false;
      onresult: ((event: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null = null;
      onerror: ((event: { error: string }) => void) | null = null;
      onend: (() => void) | null = null;
      start() {
        (window as unknown as { __marsRecognition?: MockRecognition }).__marsRecognition = this;
      }
      stop() { this.onend?.(); }
      abort() {}
    }
    class MockUtterance {
      text: string;
      rate = 1;
      onstart: (() => void) | null = null;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(text: string) { this.text = text; }
    }
    Object.defineProperty(window, "SpeechRecognition", { value: MockRecognition, configurable: true });
    Object.defineProperty(window, "SpeechSynthesisUtterance", { value: MockUtterance, configurable: true });
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: {
        cancel() {},
        speak(utterance: MockUtterance) {
          const target = window as unknown as { __marsSpoken?: string[] };
          target.__marsSpoken = [...(target.__marsSpoken || []), utterance.text];
          utterance.onstart?.();
          utterance.onend?.();
        },
      },
    });
  });

  let sentPayload: { message?: string; conversation_id?: string; mode?: string } | undefined;
  await page.route("**/api/chat", async (route) => {
    sentPayload = route.request().postDataJSON();
    await route.fulfill({ json: { answer: "This answer was spoken aloud." } });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Enable spoken replies" }).click();
  await page.getByRole("button", { name: "Start voice input" }).click();
  await expect(page.getByRole("button", { name: "Finish voice input" })).toBeVisible();

  await page.evaluate(() => {
    const target = window as unknown as { __marsRecognition?: {
      onresult?: (event: unknown) => void;
      stop(): void;
    } };
    const recognition = target.__marsRecognition;
    if (!recognition) throw new Error("Mock recognition did not start");
    recognition.onresult?.({
      resultIndex: 0,
      results: [{ isFinal: true, 0: { transcript: "Voice message from microphone" } }],
    });
    recognition.stop();
  });

  await expect(page.getByText("Voice message from microphone")).toBeVisible();
  await expect(page.getByText("This answer was spoken aloud.")).toBeVisible();
  expect(sentPayload?.message).toBe("Voice message from microphone");
  expect(sentPayload?.conversation_id).toBeTruthy();
  expect(sentPayload?.mode).toBe("standard");
  const spoken = await page.evaluate(() => (window as unknown as { __marsSpoken?: string[] }).__marsSpoken || []);
  expect(spoken).toContain("This answer was spoken aloud.");
});

test("explains when the browser does not support voice input", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, "SpeechRecognition", { value: undefined, configurable: true });
    Object.defineProperty(window, "webkitSpeechRecognition", { value: undefined, configurable: true });
  });
  await page.goto("/");
  await expect(page.getByText("Voice input works in supported Chrome or Edge browsers.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Start voice input" })).toBeDisabled();
});

test("sending typed text cancels an active microphone session without a duplicate turn", async ({ page }) => {
  await page.addInitScript(() => {
    class MockRecognition {
      lang = "";
      interimResults = false;
      continuous = false;
      onresult: ((event: unknown) => void) | null = null;
      onerror: ((event: { error: string }) => void) | null = null;
      onend: (() => void) | null = null;
      start() {}
      stop() { this.onend?.(); }
      abort() { this.onend?.(); }
    }
    Object.defineProperty(window, "SpeechRecognition", { value: MockRecognition, configurable: true });
  });
  const sentMessages: string[] = [];
  await page.route("**/api/chat", async (route) => {
    const payload = route.request().postDataJSON() as { message: string };
    sentMessages.push(payload.message);
    await route.fulfill({ json: { answer: "Typed turn received." } });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Start voice input" }).click();
  await page.getByRole("textbox", { name: "Message M.A.R.S." }).fill("Typed message");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText("Typed turn received.")).toBeVisible();
  expect(sentMessages).toEqual(["Typed message"]);
  await expect(page.getByRole("button", { name: "Start voice input" })).toBeEnabled();
});
