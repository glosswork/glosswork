/**
 * The Connected apps card (change 61, C9): nothing at all where the workspace does not offer
 * sign-in connections, the empty state, Disconnect with its confirmation, and the
 * administrator's list of everyone's.
 */
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { renderWithProviders } from "../test/renderWithProviders";
import { ConnectedAppsPanel } from "./ConnectedAppsPanel";
import type { ConnectedAppDoc } from "../api/oauth";

function app(id: string, person: string): ConnectedAppDoc {
  return {
    id,
    client: { label: "claude", name: "Claude", host: "claude.ai" },
    principal: { id: `p-${person}`, display_name: person, email: `${person}@example.com` },
    created_at: "2026-12-11T10:00:00Z",
    last_used_at: null,
    revoked_at: null,
  };
}

let offered = true;
let own: ConnectedAppDoc[] = [];
let everyone: ConnectedAppDoc[] = [];
let disconnected: string[] = [];

const server = setupServer(
  http.get("/api/v1/oauth/grants", ({ request }) => {
    if (!offered) return HttpResponse.json({ detail: "Not Found" }, { status: 404 });
    const all = new URL(request.url).searchParams.get("everyone") === "true";
    return HttpResponse.json({ grants: all ? everyone : own });
  }),
  http.delete("/api/v1/oauth/grants/:id", ({ params }) => {
    const id = String(params.id);
    disconnected.push(id);
    own = own.filter((g) => g.id !== id);
    everyone = everyone.filter((g) => g.id !== id);
    return HttpResponse.json({ ...app(id, "x"), revoked_at: "2026-12-11T11:00:00Z" });
  }),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  server.resetHandlers();
  offered = true;
  own = [];
  everyone = [];
  disconnected = [];
});
afterAll(() => server.close());

describe("ConnectedAppsPanel", () => {
  it("renders nothing where the workspace does not offer sign-in connections", async () => {
    offered = false;
    const { container } = renderWithProviders(<ConnectedAppsPanel isAdmin={false} />);
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the empty state", async () => {
    renderWithProviders(<ConnectedAppsPanel isAdmin={false} />);
    expect(
      await screen.findByText(
        "No apps are connected with your sign-in. When you connect Claude or ChatGPT, it shows here.",
      ),
    ).toBeInTheDocument();
  });

  it("disconnects after the confirmation", async () => {
    const user = userEvent.setup();
    own = [app("g1", "dana")];
    renderWithProviders(<ConnectedAppsPanel isAdmin={false} />);
    const row = await screen.findByTestId("connected-app-g1");
    await user.click(within(row).getByRole("button", { name: "Disconnect" }));
    expect(
      within(row).getByText(
        "Disconnect Claude? It stops working at once, and you can connect it again from the app.",
      ),
    ).toBeInTheDocument();
    await user.click(within(row).getByRole("button", { name: "Confirm disconnect" }));
    await screen.findByText(/No apps are connected with your sign-in/);
    expect(disconnected).toEqual(["g1"]);
  });

  it("shows an administrator everyone's, with the person", async () => {
    everyone = [app("g2", "erin")];
    renderWithProviders(<ConnectedAppsPanel isAdmin />);
    const card = await screen.findByRole("region", { name: "Everyone's connected apps" });
    expect(within(card).getByText("erin")).toBeInTheDocument();
  });

  it("does not ask for everyone's for a member", async () => {
    everyone = [app("g2", "erin")];
    renderWithProviders(<ConnectedAppsPanel isAdmin={false} />);
    await screen.findByRole("region", { name: "Connected apps" });
    expect(screen.queryByRole("region", { name: "Everyone's connected apps" })).toBeNull();
  });
});
