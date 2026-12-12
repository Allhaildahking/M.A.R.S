import { createServer } from "node:http";

const HOST = "127.0.0.1";
const PORT = 4011;
const KEY = "sb_publishable_playwright_test_key";
const API_TOKEN = "playwright-test-token";
const users = new Map();
const conversations = [];
const messages = [];
let sequence = 0;

function userForEmail(email) {
  const id = email === "other@example.com"
    ? "22222222-2222-4222-8222-222222222222"
    : "11111111-1111-4111-8111-111111111111";
  const user = {
    id, email, aud: "authenticated", role: "authenticated",
    app_metadata: { provider: "email", providers: ["email"] },
    user_metadata: {}, created_at: "2026-12-12T00:00:00.000Z",
    email_confirmed_at: "2026-12-12T00:00:00.000Z",
  };
  users.set(id, user);
  return user;
}

function userFromToken(header = "") {
  const token = header.replace(/^Bearer\s+/i, "");
  const id = token.split(".").at(-1);
  return users.get(id);
}

function sessionFor(user) {
  return {
    access_token: `test-token.${user.id}`, token_type: "bearer",
    expires_in: 3600, expires_at: Math.floor(Date.now() / 1000) + 3600,
    refresh_token: `refresh-token.${user.id}`, user,
  };
}

function send(res, status, value) {
  res.statusCode = status;
  res.setHeader("Content-Type", "application/json");
  res.end(JSON.stringify(value));
}

function noContent(res, status = 204) {
  res.statusCode = status;
  res.end();
}

async function bodyJson(req) {
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  if (!chunks.length) return {};
  return JSON.parse(Buffer.concat(chunks).toString("utf8"));
}

function answerFor(message) {
  if (message.includes("Remember the dark interface")) return "The dark interface is saved.";
  if (message.includes("Summarize the findings")) return "# Research findings\n\nThe **verified result** is ready.\n\n- First point\n- Second point";
  if (message.includes("Create a long response")) return Array.from({ length: 42 }, (_, i) => `Paragraph ${i + 1}: ${"Long transcript content. ".repeat(18)}`).join("\n\n");
  if (message.includes("First chat request")) return "Reply belongs to the first chat.";
  if (message.includes("First account private chat")) return "Private to the first account.";
  return `M.A.R.S. response: ${message}`;
}

const server = createServer(async (req, res) => {
  const origin = req.headers.origin || "http://127.0.0.1:3000";
  res.setHeader("Access-Control-Allow-Origin", origin);
  res.setHeader("Vary", "Origin");
  res.setHeader("Access-Control-Allow-Headers", "apikey,authorization,content-type,prefer,x-client-info,x-supabase-api-version");
  res.setHeader("Access-Control-Allow-Methods", "GET,POST,PATCH,DELETE,OPTIONS");
  res.setHeader("Access-Control-Expose-Headers", "content-range,content-location");
  if (req.method === "OPTIONS") return noContent(res);

  const url = new URL(req.url || "/", `http://${HOST}:${PORT}`);
  const method = req.method || "GET";

  if (url.pathname === "/__reset" && method === "POST") {
    conversations.splice(0); messages.splice(0); sequence = 0;
    return noContent(res);
  }

  if (url.pathname === "/health" || url.pathname === "/api/health") {
    return send(res, 200, { status: "ok", service: "mars-api" });
  }

  if (url.pathname === "/auth/v1/signup" && method === "POST") {
    const body = await bodyJson(req);
    if (!body.email || !body.password) return send(res, 400, { message: "Email and password are required." });
    return send(res, 200, sessionFor(userForEmail(body.email)));
  }

  if (url.pathname === "/auth/v1/token" && method === "POST") {
    const body = await bodyJson(req);
    if (url.searchParams.get("grant_type") === "refresh_token") {
      const id = String(body.refresh_token || "").split(".").at(-1);
      const user = users.get(id);
      if (!user) return send(res, 400, { message: "Invalid refresh token." });
      return send(res, 200, sessionFor(user));
    }
    if (!body.email || !body.password) return send(res, 400, { message: "Invalid credentials." });
    return send(res, 200, sessionFor(userForEmail(body.email)));
  }

  if (url.pathname === "/auth/v1/user" && method === "GET") {
    const user = userFromToken(req.headers.authorization);
    return user ? send(res, 200, user) : send(res, 401, { message: "Invalid token." });
  }

  if (url.pathname === "/auth/v1/logout" && method === "POST") return noContent(res);

  if (url.pathname.startsWith("/rest/v1/")) {
    if (req.headers.apikey !== KEY) return send(res, 401, { message: "Invalid API key." });
    const user = userFromToken(req.headers.authorization);
    if (!user) return send(res, 401, { message: "Authentication required." });
    const table = url.pathname.split("/").at(-1);

    if (table === "chat_conversations") {
      if (method === "GET") {
        const idFilter = url.searchParams.get("id")?.replace(/^eq\./, "");
        const rows = conversations.filter((row) => row.owner_id === user.id && (!idFilter || row.id === idFilter));
        return send(res, 200, rows);
      }
      if (method === "POST") {
        const payload = await bodyJson(req);
        const item = Array.isArray(payload) ? payload[0] : payload;
        const row = {
          id: `00000000-0000-4000-8000-${String(++sequence).padStart(12, "0")}`,
          owner_id: user.id, title: item.title || "New chat", created_at: new Date().toISOString(), updated_at: new Date().toISOString(),
        };
        conversations.push(row);
        const accept = req.headers.accept || "";
        return send(res, 201, accept.includes("vnd.pgrst.object") ? row : [row]);
      }
      const id = url.searchParams.get("id")?.replace(/^eq\./, "");
      if (method === "PATCH") {
        const patch = await bodyJson(req);
        const row = conversations.find((item) => item.id === id && item.owner_id === user.id);
        if (row) Object.assign(row, patch);
        return noContent(res);
      }
      if (method === "DELETE") {
        const index = conversations.findIndex((item) => item.id === id && item.owner_id === user.id);
        if (index >= 0) {
          conversations.splice(index, 1);
          for (let i = messages.length - 1; i >= 0; i--) if (messages[i].conversation_id === id) messages.splice(i, 1);
        }
        return noContent(res);
      }
    }

    if (table === "chat_messages") {
      if (method === "GET") {
        const ownedIds = new Set(conversations.filter((row) => row.owner_id === user.id).map((row) => row.id));
        return send(res, 200, messages.filter((row) => ownedIds.has(row.conversation_id)));
      }
      if (method === "POST") {
        const payload = await bodyJson(req);
        const items = Array.isArray(payload) ? payload : [payload];
        for (const item of items) {
          const parent = conversations.find((row) => row.id === item.conversation_id && row.owner_id === user.id);
          if (!parent) return send(res, 403, { message: "Conversation ownership check failed." });
          messages.push({ ...item, id: `message-${++sequence}`, created_at: new Date().toISOString() });
        }
        return noContent(res, 201);
      }
    }
    return send(res, 405, { message: "Unsupported database operation." });
  }

  if (url.pathname === "/v1/chat" && method === "POST") {
    if (req.headers.authorization !== `Bearer ${API_TOKEN}` || !req.headers["x-mars-session"] || !req.headers["x-mars-authenticated-user"]) {
      return send(res, 401, { detail: "Unauthorized backend request." });
    }
    const body = await bodyJson(req);
    return send(res, 200, { answer: answerFor(String(body.message || "")), conversation_id: body.conversation_id });
  }

  return send(res, 404, { message: "Not found." });
});

server.listen(PORT, HOST);
