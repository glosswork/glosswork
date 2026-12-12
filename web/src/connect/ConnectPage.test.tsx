/**
 * The consent screen (change 61): C1's words, Connect and Cancel as a CSRF-carrying `fetch`
 * that names the person shown, the window sent to the app's address, and C8 for a request
 * that cannot be read.
 */
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import { ConnectPage } from "./ConnectPage";
import { EXPIRED_MESSAGE, leaveFor } from "./consent";

const REQUEST = {
  request_id: "req_1",
  client: { label: "claude", name: "Claude", host: "claude.ai" },
  principal: { id: "p1", display_name: "Dana", email: "dana@example.com" },
  workspace_name: "Acme",
  expires_at: "2026-12-11T12:10:00Z",
};

let decisions: { approve: boolean; principal_id: string; csrf: string | null }[] = [];

const server = setupServer(
  http.get("/api/v1/oauth/requests/req_1", () => HttpResponse.json(REQUEST)),
  http.get("/api/v1/oauth/requests/gone", () =>
    HttpResponse.json(
      { error: { code: "conflict", message: EXPIRED_MESSAGE, details: {} } },
      { status: 409 },
    ),
  ),
  http.post("/api/v1/oauth/requests/req_1/decision", async ({ request }) => {
    const body = (await request.json()) as { approve: boolean; principal_id: string };
    decisions.push({ ...body, csrf: request.headers.get("X-GW-CSRF") });
    const query = body.approve ? "code=c1&state=s&iss=x" : "error=access_denied&state=s&iss=x";
    return HttpResponse.json({ redirect_to: `https://claude.ai/api/mcp/auth_callback?${query}` });
  }),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  server.resetHandlers();
  decisions = [];
  vi.restoreAllMocks();
  document.cookie = "gw_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
});
afterAll(() => server.close());

function renderAt(requestId: string) {
  renderWithProviders(
    <Routes>
      <Route path="/workspace/connect/:requestId" element={<ConnectPage />} />
    </Routes>,
    { route: `/workspace/connect/${requestId}` },
  );
}

describe("ConnectPage", () => {
  it("names the app, the workspace and the person, and warns about a sent link", async () => {
    renderAt("req_1");
    expect(
      await screen.findByRole("heading", { name: "Connect Claude to Acme?" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Claude \(claude\.ai\) is asking to work in Acme as you, Dana \(dana@example\.com\)\./),
    ).toBeInTheDocument();
    expect(screen.getByTestId("connect-warning")).toHaveTextContent(
      "Connect only if you clicked Connect in Claude yourself just now. If someone sent you this link, click Cancel.",
    );
    expect(screen.getByText("After you connect, you go back to claude.ai.")).toBeInTheDocument();
  });

  it("Connect sends the decision with the CSRF header and goes to the app's address", async () => {
    const user = userEvent.setup();
    document.cookie = "gw_csrf=csrf-value; path=/";
    const go = vi.spyOn(leaveFor, "go").mockImplementation(() => undefined);
    renderAt("req_1");
    await user.click(await screen.findByTestId("connect-approve"));
    await vi.waitFor(() => expect(go).toHaveBeenCalled());
    expect(decisions).toEqual([{ approve: true, principal_id: "p1", csrf: "csrf-value" }]);
    expect(go).toHaveBeenCalledWith("https://claude.ai/api/mcp/auth_callback?code=c1&state=s&iss=x");
  });

  it("Cancel sends a refusal and still returns to the app", async () => {
    const user = userEvent.setup();
    const go = vi.spyOn(leaveFor, "go").mockImplementation(() => undefined);
    renderAt("req_1");
    await user.click(await screen.findByTestId("connect-cancel"));
    await vi.waitFor(() => expect(go).toHaveBeenCalled());
    expect(decisions[0].approve).toBe(false);
    expect(go.mock.calls[0][0]).toContain("error=access_denied");
  });

  it("shows C8 for a request it cannot read", async () => {
    renderAt("gone");
    expect(await screen.findByTestId("connect-expired")).toHaveTextContent(EXPIRED_MESSAGE);
    expect(screen.queryByTestId("connect-approve")).not.toBeInTheDocument();
  });
});
