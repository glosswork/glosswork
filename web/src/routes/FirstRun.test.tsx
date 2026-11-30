import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { FirstRun } from "./FirstRun";
import { createQueryClient } from "../app/queryClient";
import { AuthProvider } from "../auth/AuthProvider";
import { DEFAULT_TEST_PRINCIPAL, renderWithProviders } from "../test/renderWithProviders";
import { CREATOR_PRINCIPAL } from "../test/identityFixtures";

/**
 * `docs/DESIGN.md` 8.5, the screen a fresh workspace opens on.
 *
 * The copy is the reference still's (`docs/design/counterpart-firstrun-light.png`), less the
 * template clause: the still offers "Start with a template" and no template gallery exists.
 */
const PLAINTEXT = "gw_pat_firstrunfirstrunfirstrunfirstrun";
const KIT_URL = "https://github.com/glosswork/glosswork-connect#what-connects-without-any-of-this";
let mintBodies: unknown[] = [];

const server = setupServer(
  http.get("/api/v1/workspace", () =>
    HttpResponse.json({
      name: "Northwind Advisory",
      people: 6,
      agents: 3,
      mcp_url: "https://northwind.glosswork.app/mcp",
    }),
  ),
  http.get("/api/v1/access-tokens", () => HttpResponse.json({ access_tokens: [] })),
  http.post("/api/v1/access-tokens", async ({ request }) => {
    const body = (await request.json()) as { name: string; scope: string; agent_label?: string };
    mintBodies.push(body);
    return HttpResponse.json(
      {
        id: `token-${mintBodies.length}`,
        principal_id: DEFAULT_TEST_PRINCIPAL.id,
        name: body.name,
        token_prefix: "gw_pat_f",
        scope: body.scope,
        expires_at: null,
        last_used_at: null,
        revoked_at: null,
        created_at: "2026-11-30T10:00:00",
        created_by: DEFAULT_TEST_PRINCIPAL.id,
        agent_label: body.agent_label ?? null,
        token: PLAINTEXT,
      },
      { status: 201 },
    );
  }),
);

beforeAll(() => server.listen());
afterEach(() => {
  server.resetHandlers();
  vi.restoreAllMocks();
  mintBodies = [];
});
afterAll(() => server.close());

describe("FirstRun", () => {
  it("asks the question, as the page's only h1", async () => {
    renderWithProviders(<FirstRun />);

    const heading = await screen.findByRole("heading", { level: 1 });
    expect(heading).toHaveTextContent("What do you want to keep track of?");
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  });

  it("sets the second clause in the agent colour, because it is addressed to an agent", async () => {
    // Sampling the reference stills returns exactly --color-agent-ink in both themes.
    renderWithProviders(<FirstRun />);

    const heading = await screen.findByRole("heading", { level: 1 });
    const accent = within(heading).getByText("keep track of?");
    expect(accent.className).toContain("text-agent-ink");
  });

  it("sets the question in the display face at the 8.5 size", async () => {
    renderWithProviders(<FirstRun />);

    const heading = await screen.findByRole("heading", { level: 1 });
    expect(heading.className).toContain("font-display");
    // --text-5xl is 36px, the size 8.5 names. Asserted as the token, not the number,
    // so the scale stays the single place the number lives.
    expect(heading.className).toContain("text-5xl");
  });

  it("prints the deployment's own MCP URL, from the server rather than the browser", async () => {
    renderWithProviders(<FirstRun />);

    // Twice since change 57: on its own in step 2, and inside the prompt in step 3.
    const address = await screen.findByTestId("first-run-address");
    await vi.waitFor(() => expect(address).toHaveTextContent("https://northwind.glosswork.app/mcp"));
    expect(screen.getByTestId("prompt-block-text")).toHaveTextContent(
      "https://northwind.glosswork.app/mcp",
    );
  });

  it("falls back to the browser's origin when the deployment declared no base URL", async () => {
    server.use(
      http.get("/api/v1/workspace", () =>
        HttpResponse.json({ name: null, people: 1, agents: 0, mcp_url: null }),
      ),
    );
    renderWithProviders(<FirstRun />);

    const address = await screen.findByTestId("first-run-address");
    await vi.waitFor(() => expect(address).toHaveTextContent(`${window.location.origin}/mcp`));
    expect(screen.getByTestId("prompt-block-text")).toHaveTextContent(
      `${window.location.origin}/mcp`,
    );
  });

  it("offers the schema editor for building by hand, and no template gallery", async () => {
    renderWithProviders(<FirstRun />);

    const link = await screen.findByRole("link", { name: "set up a type by hand" });
    expect(link).toHaveAttribute("href", "/workspace/schema/new");
    expect(screen.queryByText(/template/i)).not.toBeInTheDocument();
  });

  it("says what to do in three numbered steps, in the order they are done (change 57)", async () => {
    renderWithProviders(<FirstRun />);

    expect(
      await screen.findByText(
        "Nothing is set up yet, and that is the point. Your agent builds it. Three steps:",
      ),
    ).toBeInTheDocument();
    const steps = within(screen.getByRole("list", { name: "Three steps" })).getAllByRole(
      "listitem",
    );
    expect(steps).toHaveLength(3);
    expect(steps[0]).toHaveTextContent(/^Make an access token for your agent\./);
    expect(steps[1]).toHaveTextContent(
      /^Add Glosswork to your agent with this address and that token\./,
    );
    expect(steps[2]).toHaveTextContent(/^Paste this into your agent\./);
  });

  it("links to the connection kit for how each agent is pointed at the address", async () => {
    renderWithProviders(<FirstRun />);

    const link = await screen.findByRole("link", {
      name: "How to add it to Claude, Cursor and others",
    });
    expect(link).toHaveAttribute("href", KIT_URL);
  });

  it("shows the address on its own with a Copy address button", async () => {
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
    renderWithProviders(<FirstRun />);

    const address = await screen.findByTestId("first-run-address");
    await vi.waitFor(() =>
      expect(address).toHaveTextContent(/^https:\/\/northwind\.glosswork\.app\/mcp$/),
    );
    await user.click(screen.getByRole("button", { name: "Copy address" }));
    expect(writeText).toHaveBeenCalledWith("https://northwind.glosswork.app/mcp");
  });

  it("makes a token on the screen: the highest scope allowed, the agent as name and label", async () => {
    const user = userEvent.setup();
    renderWithProviders(<FirstRun />);

    const agent = await screen.findByLabelText("Which agent is this for?");
    expect(agent).toHaveValue("claude");
    await user.click(screen.getByRole("button", { name: "Make token" }));

    const dialog = await screen.findByTestId("minted-token-dialog");
    expect(within(dialog).getByTestId("minted-token-plaintext")).toHaveTextContent(PLAINTEXT);
    expect(
      within(dialog).getByText(
        "You will not see this token again. Copy it now and store it somewhere safe.",
      ),
    ).toBeInTheDocument();
    expect(mintBodies).toEqual([{ name: "claude", scope: "admin", agent_label: "claude" }]);
    // The token never reaches the prompt or the page outside the dialog.
    expect(screen.getByTestId("prompt-block-text")).not.toHaveTextContent(PLAINTEXT);
  });

  it("mints at a creator's ceiling too, which is admin", async () => {
    const user = userEvent.setup();
    renderWithProviders(<FirstRun />, { principal: CREATOR_PRINCIPAL });

    await user.click(await screen.findByRole("button", { name: "Make token" }));
    await screen.findByTestId("minted-token-dialog");
    expect(mintBodies).toEqual([{ name: "claude", scope: "admin", agent_label: "claude" }]);
  });

  it("after Done says the token was made, links to Setup, and offers another only on request", async () => {
    const user = userEvent.setup();
    renderWithProviders(<FirstRun />);

    await user.click(await screen.findByRole("button", { name: "Make token" }));
    await user.click(
      within(await screen.findByTestId("minted-token-dialog")).getByRole("button", {
        name: "Done",
      }),
    );

    expect(screen.queryByTestId("minted-token-dialog")).not.toBeInTheDocument();
    expect(screen.queryByText(PLAINTEXT)).not.toBeInTheDocument();
    expect(screen.getByTestId("first-run-token-made")).toHaveTextContent(
      "Token made. You can revoke it in Setup.",
    );
    expect(screen.getByRole("link", { name: "Setup" })).toHaveAttribute("href", "/workspace/setup");
    expect(screen.queryByRole("button", { name: "Make token" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Make another" }));
    expect(screen.getByRole("button", { name: "Make token" })).toBeInTheDocument();
  });

  it("keeps no copy of the plaintext in the query client after Done (F4)", async () => {
    const user = userEvent.setup();
    const queryClient = createQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <AuthProvider initialPrincipal={DEFAULT_TEST_PRINCIPAL}>
          <MemoryRouter>
            <FirstRun />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    );

    await user.click(await screen.findByRole("button", { name: "Make token" }));
    const dialog = await screen.findByTestId("minted-token-dialog");
    await user.click(within(dialog).getByRole("button", { name: "Done" }));

    await vi.waitFor(() => {
      const held = queryClient
        .getMutationCache()
        .getAll()
        .some((mutation) => JSON.stringify(mutation.state).includes(PLAINTEXT));
      expect(held).toBe(false);
    });
  });

  it("renders nothing agent-flavoured that docs/DESIGN.md 5 forbids", async () => {
    const { container } = renderWithProviders(<FirstRun />);
    await screen.findByRole("heading", { level: 1 });

    const text = container.textContent ?? "";
    for (const forbidden of ["AI", "assistant", "automation", "smart", "magic", "!"]) {
      expect(text).not.toContain(forbidden);
    }
  });
});
