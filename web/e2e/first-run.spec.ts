/**
 * The first-run screen (`docs/DESIGN.md` 8.5): what a workspace with nothing in it opens on.
 *
 * **Why this spec signs in as a principal it creates rather than as the e2e admin.** The screen
 * renders when `list_object_types` comes back empty, and this server's database is full of
 * fixture types by the time any spec runs. That list is filtered per principal to the
 * types the caller holds `read` on (FR-I11), and every object type is closed by default, so a
 * **creator with no grants** sees a genuinely empty list from the real server. No mock, no second
 * database, no fourth port. Intercepting the route with `page.route` would be simpler, but this
 * way the server actually returns the empty list, which is the one leg interception could not
 * cover.
 *
 * A `creator` rather than an `admin`, because an admin is implicitly admin on every type and
 * would see all of them.
 */
import { expect, test, request as apiRequestModule, type APIRequestContext } from "@playwright/test";
import { E2E_AUTH_HEADER, E2E_BASE_URL, signInAs } from "./constants";

const FRESH_EMAIL = "e2e-first-run@example.com";
const FRESH_PASSWORD = "e2e-first-run-passw0rd!";
const QUESTION = "What do you want to keep track of?";

let apiContext: APIRequestContext;

test.beforeAll(async () => {
  apiContext = await apiRequestModule.newContext({
    baseURL: E2E_BASE_URL,
    extraHTTPHeaders: E2E_AUTH_HEADER,
  });
  // Idempotent across retries: a second POST for the same email is refused, and the account
  // from the first attempt is the one this spec then signs in as.
  const response = await apiContext.post("/api/v1/principals", {
    data: {
      type: "user",
      display_name: "E2E First Run",
      email: FRESH_EMAIL,
      role: "creator",
      password: FRESH_PASSWORD,
    },
  });
  expect(
    response.ok() || response.status() === 409 || response.status() === 422,
    await response.text(),
  ).toBeTruthy();
});

test.afterAll(async () => {
  await apiContext.dispose();
});

test("a workspace with nothing in it asks the question", async ({ page }) => {
  await signInAs(page, FRESH_EMAIL, FRESH_PASSWORD);
  await page.goto("/");

  await expect(page.getByRole("heading", { level: 1, name: QUESTION })).toBeVisible();
  await expect(page.getByRole("link", { name: "set up a type by hand" })).toHaveAttribute(
    "href",
    "/workspace/schema/new",
  );
});

test("Copy places the prompt, carrying this deployment's own /mcp URL, on the clipboard", async ({
  page,
  context,
}) => {
  // Chromium gates `navigator.clipboard.readText` on a permission the browser will not prompt
  // for in a test. Granting both is what lets this assert the clipboard's real contents rather
  // than that a handler was called.
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await signInAs(page, FRESH_EMAIL, FRESH_PASSWORD);
  await page.goto("/");

  await expect(page.getByRole("heading", { level: 1, name: QUESTION })).toBeVisible();

  // Read from the run rather than written as a constant (docs/changes/README.md: "a count in an
  // assertion comes from the run, not from a constant"). `GW_BASE_URL` is set to this server's
  // own origin in playwright.config.ts, so the URL the screen prints must be that origin's /mcp.
  const expectedUrl = new URL("/mcp", page.url()).href;
  await expect(page.getByTestId("prompt-block-text")).toContainText(expectedUrl);

  // Exact, because the screen also carries "Copy address" (change 57), and a role name is
  // matched as a substring unless told otherwise.
  await page.getByRole("button", { name: "Copy", exact: true }).click();

  const clipboard = await page.evaluate(() => navigator.clipboard.readText());
  expect(clipboard).toContain(expectedUrl);
  // The copied text is the displayed text, asserted across the process boundary rather than
  // only in jsdom.
  expect(clipboard).toBe(await page.getByTestId("prompt-block-text").textContent());
});

/**
 * Change 57, clause 3: a person on the first screen gets a token that does the prompt's job.
 * "Working" means it builds a type over `/mcp`, not only that it connects: `initialize`
 * succeeds for a `read` token, which cannot do what the prompt asks (F6).
 *
 * Its own grantless creator, made in the test with a fresh address, because the type this test
 * creates is that creator's, and a creator who holds a type no longer sees first run. Sharing
 * `FRESH_EMAIL` would take the screen away from the two tests above on a retry.
 */
test("a token made on the first screen connects over /mcp and builds a type", async ({
  page,
}) => {
  const stamp = `${Date.now()}${Math.floor(Math.random() * 1000)}`;
  const email = `e2e-first-token-${stamp}@example.com`;
  const created = await apiContext.post("/api/v1/principals", {
    data: {
      type: "user",
      display_name: "E2E First Token",
      email,
      role: "creator",
      password: FRESH_PASSWORD,
    },
  });
  expect(created.ok(), await created.text()).toBeTruthy();

  await signInAs(page, email, FRESH_PASSWORD);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: QUESTION })).toBeVisible();

  await expect(page.getByLabel("Which agent is this for?")).toHaveValue("claude");
  await page.getByRole("button", { name: "Make token" }).click();
  const dialog = page.getByTestId("minted-token-dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("You will not see this token again.");
  const token = (await dialog.getByTestId("minted-token-plaintext").textContent())?.trim() ?? "";
  expect(token).toMatch(/^gw_pat_/);
  await dialog.getByRole("button", { name: "Done" }).click();
  await expect(page.getByTestId("first-run-token-made")).toContainText("Token made.");

  // A context with no default credential, so the only one sent is the token just made.
  const agent = await apiRequestModule.newContext({ baseURL: E2E_BASE_URL });
  try {
    const headers = {
      Authorization: `Bearer ${token}`,
      Accept: "application/json, text/event-stream",
      "Content-Type": "application/json",
    };
    const initialize = await agent.post("/mcp", {
      headers,
      data: {
        jsonrpc: "2.0",
        id: 1,
        method: "initialize",
        params: {
          protocolVersion: "2025-06-18",
          capabilities: {},
          clientInfo: { name: "e2e-first-run", version: "0" },
        },
      },
    });
    const initialized = (await initialize.json()) as Record<string, unknown>;
    expect(initialized.error, JSON.stringify(initialized)).toBeUndefined();
    expect(initialized.result, JSON.stringify(initialized)).toBeDefined();

    const letters = stamp
      .slice(-4)
      .split("")
      .map((digit) => String.fromCharCode(65 + Number(digit)))
      .join("");
    const build = await agent.post("/mcp", {
      headers,
      data: {
        jsonrpc: "2.0",
        id: 2,
        method: "tools/call",
        params: {
          name: "create_object_type",
          arguments: {
            key: `first_run_${stamp}`,
            name: "Thing",
            name_plural: "Things",
            description: "A type made by the first-run token test, to prove the token can build.",
            key_prefix: `FR${letters}`,
          },
        },
      },
    });
    const built = (await build.json()) as { error?: unknown; result?: { isError?: boolean } };
    expect(built.error, JSON.stringify(built)).toBeUndefined();
    expect(built.result, JSON.stringify(built)).toBeDefined();
    expect(built.result?.isError, JSON.stringify(built)).not.toBe(true);
  } finally {
    await agent.dispose();
  }
});
