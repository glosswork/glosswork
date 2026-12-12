/**
 * Connecting Claude by sign-in, end to end (change 61, AC1), against a hosted workspace with
 * `GW_OAUTH_ENABLED=true`, emailed codes through the fake relay, and a loopback `GW_BASE_URL`.
 *
 * The browser plays the person and this spec plays Claude. The spec opens the authorize address
 * exactly as claude.ai would, with Claude's pinned client document and return address. When the
 * consent screen sends the window back to claude.ai, `page.route` catches that navigation and
 * reads `code`, `state` and `iss` from it, so no test-only client exists in the product. The spec
 * then does what Claude's servers do: exchanges the code and calls `/mcp` with the token.
 *
 * **Its own server and administrator** (`e2e/constants.ts`), so no other spec asks the same
 * address for a code at the same time.
 */
import { createHash, randomBytes } from "node:crypto";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { OAUTH_BASE_URL, OAUTH_ADMIN_EMAIL, RELAY_BASE_URL } from "./constants";

test.use({ baseURL: OAUTH_BASE_URL });

const CLAUDE_CLIENT_ID = "https://claude.ai/oauth/mcp-oauth-client-metadata";
const CLAUDE_REDIRECT = "https://claude.ai/api/mcp/auth_callback";
const MCP_HEADERS = { Accept: "application/json, text/event-stream" };

interface RelayMessage {
  template: string;
  to: string;
  fields: Record<string, string>;
}

function unique(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
}

async function sentTo(request: APIRequestContext, address: string): Promise<RelayMessage[]> {
  const response = await request.get(`${RELAY_BASE_URL}/sent`);
  const body = (await response.json()) as { sent: RelayMessage[] };
  return body.sent.filter((message) => message.to === address);
}

/** On a sign-in page already showing, ask for a code and enter the one the relay received. */
async function enterCode(page: Page, request: APIRequestContext, address: string) {
  const before = (await sentTo(request, address)).length;
  await page.getByTestId("code-email").fill(address);
  await page.getByTestId("code-send").click();
  await expect(page.getByTestId("code-sent")).toBeVisible();
  await expect
    .poll(async () => (await sentTo(request, address)).length, { timeout: 10_000 })
    .toBe(before + 1);
  const messages = await sentTo(request, address);
  await page.getByTestId("code-value").fill(messages[messages.length - 1].fields.code);
  await page.getByTestId("code-submit").click();
}

async function csrfOf(page: Page): Promise<string> {
  const cookies = await page.context().cookies(OAUTH_BASE_URL);
  const csrf = cookies.find((cookie) => cookie.name === "gw_csrf");
  expect(csrf).toBeDefined();
  return csrf!.value;
}

function pkce() {
  const verifier = randomBytes(32).toString("base64url");
  const challenge = createHash("sha256").update(verifier).digest("base64url");
  return { verifier, challenge };
}

function authorizeAddress(challenge: string, state: string): string {
  const query = new URLSearchParams({
    response_type: "code",
    client_id: CLAUDE_CLIENT_ID,
    redirect_uri: CLAUDE_REDIRECT,
    code_challenge: challenge,
    code_challenge_method: "S256",
    state,
    resource: `${OAUTH_BASE_URL}/mcp`,
  });
  return `/api/v1/oauth/authorize?${query.toString()}`;
}

async function callTool(
  request: APIRequestContext,
  token: string,
  name: string,
  args: Record<string, unknown>,
) {
  return request.post(`${OAUTH_BASE_URL}/mcp`, {
    headers: { ...MCP_HEADERS, Authorization: `Bearer ${token}` },
    data: { jsonrpc: "2.0", id: 1, method: "tools/call", params: { name, arguments: args } },
  });
}

test("a person connects Claude by signing in, and Claude writes as them", async ({
  page,
  browser,
  request,
}) => {
  test.setTimeout(90_000);
  const member = unique("member");

  // An administrator invites the person, as a creator so they can make a list to write in.
  await page.goto("/login");
  await enterCode(page, request, OAUTH_ADMIN_EMAIL);
  await expect(page.getByTestId("current-principal")).toBeVisible();
  const adminCsrf = await csrfOf(page);
  const invited = await page.request.post("/api/v1/invites", {
    headers: { "X-GW-CSRF": adminCsrf },
    data: { email: member, display_name: "Connecting Member", role: "creator" },
  });
  expect(invited.ok()).toBeTruthy();

  const person = await browser.newContext({ baseURL: OAUTH_BASE_URL });
  try {
    const personPage = await person.newPage();
    let callback: URL | null = null;
    await personPage.route("https://claude.ai/**", async (route) => {
      callback = new URL(route.request().url());
      await route.fulfill({ status: 200, contentType: "text/html", body: "<p>claude.ai</p>" });
    });

    // Claude sends the person to the workspace; signed out, they meet the sign-in page,
    // which says what they are connecting.
    const { verifier, challenge } = pkce();
    const state = randomBytes(16).toString("hex");
    await personPage.goto(authorizeAddress(challenge, state));
    await expect(personPage.getByTestId("login-connecting")).toHaveText(
      "You are signing in to connect Claude. Only people this workspace has invited can connect. If no code arrives, ask a workspace administrator to invite this address.",
    );
    await enterCode(personPage, request, member);

    // Back on the consent screen, signed in.
    await expect(personPage).toHaveURL(/\/workspace\/connect\//);
    await expect(personPage.getByRole("heading", { name: /^Connect Claude to / })).toBeVisible();
    await expect(personPage.getByTestId("connect-warning")).toBeVisible();
    await personPage.getByTestId("connect-approve").click();
    await expect.poll(() => callback?.toString() ?? "", { timeout: 10_000 }).toContain("code=");

    const returned = callback as unknown as URL;
    expect(`${returned.origin}${returned.pathname}`).toBe(CLAUDE_REDIRECT);
    expect(returned.searchParams.get("state")).toBe(state);
    expect(returned.searchParams.get("iss")).toBe(OAUTH_BASE_URL);

    // Claude's servers exchange the code.
    const exchanged = await request.post(`${OAUTH_BASE_URL}/api/v1/oauth/token`, {
      form: {
        grant_type: "authorization_code",
        code: returned.searchParams.get("code")!,
        client_id: CLAUDE_CLIENT_ID,
        redirect_uri: CLAUDE_REDIRECT,
        code_verifier: verifier,
        resource: `${OAUTH_BASE_URL}/mcp`,
      },
    });
    expect(exchanged.status()).toBe(200);
    const pair = (await exchanged.json()) as { access_token: string; refresh_token: string };

    // Claude makes a list and writes a record in it, naming no agent. The key and prefix are
    // fresh per attempt, because a retry meets the same server and keys are never reused.
    const suffix = Array.from(randomBytes(4), (b) => String.fromCharCode(97 + (b % 26))).join("");
    const typeKey = `connected_${suffix}`;
    const madeType = await callTool(request, pair.access_token, "create_object_type", {
      key: typeKey,
      name: "Connected note",
      name_plural: "Connected notes",
      description: "Notes written through a sign-in connection.",
      key_prefix: `C${suffix.toUpperCase()}`,
      fields: [{ key: "title", name: "Title", type: "short_text", description: "What it is." }],
    });
    expect(madeType.status()).toBe(200);
    const madeTypeBody = (await madeType.json()) as { result: { isError?: boolean } };
    expect(madeTypeBody.result.isError ?? false, JSON.stringify(madeTypeBody)).toBe(false);
    const made = await callTool(request, pair.access_token, "create_record", {
      object_type: typeKey,
      values: { title: "Written by Claude" },
    });
    expect(made.status()).toBe(200);
    const madeBody = (await made.json()) as {
      result: { isError?: boolean; structuredContent: { key: string } };
    };
    expect(madeBody.result.isError ?? false, JSON.stringify(madeBody)).toBe(false);
    const recordKey = madeBody.result.structuredContent.key;

    // The record's history names the person, marked as made with Claude.
    const history = await page.request.get(`/api/v1/records/${recordKey}/history`);
    expect(history.ok()).toBeTruthy();
    const events = ((await history.json()) as { events: Record<string, unknown>[] }).events;
    const created = events.find((event) => event.action === "create");
    expect(created?.principal_display_name).toBe("Connecting Member");
    expect(JSON.stringify(created?.agent_label)).toContain("claude");

    // The person's Setup page lists the connection.
    await personPage.goto("/workspace/setup");
    const connected = personPage.getByRole("region", { name: "Connected apps" });
    await expect(connected.getByText("Claude")).toBeVisible();

    // The administrator deactivates the person; Claude's next call is refused with a 401.
    const principals = await page.request.get("/api/v1/principals");
    const people = ((await principals.json()) as { principals: { id: string; email: string }[] })
      .principals;
    const id = people.find((p) => p.email === member)?.id;
    expect(id).toBeDefined();
    const deactivated = await page.request.delete(`/api/v1/principals/${id}`, {
      headers: { "X-GW-CSRF": adminCsrf },
    });
    expect(deactivated.ok()).toBeTruthy();
    const refused = await callTool(request, pair.access_token, "list_object_types", {});
    expect(refused.status()).toBe(401);
    expect(refused.headers()["www-authenticate"]).toContain('error="invalid_token"');
  } finally {
    await person.close();
  }

  // Someone the workspace never invited is shown the same sentence, and is sent no code.
  const stranger = await browser.newContext({ baseURL: OAUTH_BASE_URL });
  try {
    const strangerPage = await stranger.newPage();
    const nobody = unique("uninvited");
    await strangerPage.goto(authorizeAddress(pkce().challenge, "s"));
    await expect(strangerPage.getByTestId("login-connecting")).toContainText(
      "Only people this workspace has invited can connect.",
    );
    await strangerPage.getByTestId("code-email").fill(nobody);
    await strangerPage.getByTestId("code-send").click();
    await expect(strangerPage.getByTestId("code-sent")).toBeVisible();
    expect(await sentTo(request, nobody)).toEqual([]);
  } finally {
    await stranger.close();
  }
});
