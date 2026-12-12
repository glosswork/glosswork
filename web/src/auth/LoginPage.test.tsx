import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { act, fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../test/renderWithProviders";
import { RequireAuth } from "./RequireAuth";
import { LoginPage } from "./LoginPage";
import tileUrl from "../brand/mark-tile.svg";
import { AUTH_MODES_TIMEOUT_MS } from "../api/auth";
import { AUTH_MODES_MAX_AUTO_RETRIES, AUTH_MODES_RETRY_INTERVAL_MS } from "./authModesRetry";

function ProtectedPage() {
  return <h1>Protected content</h1>;
}

function TestApp() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/protected"
        element={
          <RequireAuth>
            <ProtectedPage />
          </RequireAuth>
        }
      />
    </Routes>
  );
}

let modes = { standalone: true, oidc: false, email_code: false };
/** Every code the fake workspace sent, by address; `verify` accepts only the last one. */
let sentCodes: Record<string, string> = {};
let codeRequests = 0;

const REQUEST_MESSAGE =
  "If this address can sign in here, a code is on its way. It works for 10 minutes.";
const VERIFY_FAILURE = "That code is not right, or it has expired. Ask for a new code.";

const server = setupServer(
  http.get("/api/v1/auth/modes", () => HttpResponse.json(modes)),
  http.post("/api/v1/auth/code/request", async ({ request }) => {
    const body = (await request.json()) as { email: string };
    codeRequests += 1;
    sentCodes[body.email] = String(100000 + codeRequests);
    return HttpResponse.json({ message: REQUEST_MESSAGE }, { status: 202 });
  }),
  http.post("/api/v1/auth/code/verify", async ({ request }) => {
    const body = (await request.json()) as { email: string; code: string };
    if (sentCodes[body.email] === body.code) {
      return HttpResponse.json({
        id: "p2",
        display_name: "Ada",
        email: body.email,
        type: "user",
        role: "member",
        scope: "write",
        auth_method: "session",
        auth_provider: "local",
      });
    }
    return HttpResponse.json(
      { error: { code: "invalid_credentials", message: VERIFY_FAILURE, details: {} } },
      { status: 401 },
    );
  }),
  http.post("/api/v1/auth/login", async ({ request }) => {
    const body = (await request.json()) as { email: string; password: string };
    if (body.email === "dana@example.com" && body.password === "correct-horse-battery-staple") {
      return HttpResponse.json({
        id: "p1",
        display_name: "Dana",
        email: "dana@example.com",
        type: "user",
        role: "member",
        scope: "write",
        auth_method: "session",
      });
    }
    return HttpResponse.json(
      {
        error: {
          code: "invalid_credentials",
          message: "Email or password is incorrect.",
          details: {},
        },
      },
      { status: 401 },
    );
  }),
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  server.resetHandlers();
  modes = { standalone: true, oidc: false, email_code: false };
  sentCodes = {};
  codeRequests = 0;
});
afterAll(() => server.close());

describe("LoginPage", () => {
  it("redirects an unauthenticated visitor from a protected route to /login", async () => {
    renderWithProviders(<TestApp />, { route: "/protected", principal: null });

    expect(await screen.findByTestId("login-email")).toBeInTheDocument();
    expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
  });

  it("signs in and returns to the originally requested route", async () => {
    const user = userEvent.setup();
    renderWithProviders(<TestApp />, { route: "/protected", principal: null });

    await user.type(await screen.findByTestId("login-email"), "dana@example.com");
    await user.type(screen.getByTestId("login-password"), "correct-horse-battery-staple");
    await user.click(screen.getByTestId("login-submit"));

    expect(await screen.findByText("Protected content")).toBeInTheDocument();
  });

  it("renders the server's failure message without distinguishing which half was wrong", async () => {
    const user = userEvent.setup();
    renderWithProviders(<TestApp />, { route: "/protected", principal: null });

    await user.type(await screen.findByTestId("login-email"), "nobody@example.com");
    await user.type(screen.getByTestId("login-password"), "wrong-password");
    await user.click(screen.getByTestId("login-submit"));

    const error = await screen.findByTestId("login-error");
    expect(error).toHaveTextContent("Email or password is incorrect.");
    expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
  });

  it("shows only the password form in standalone mode", async () => {
    modes = { standalone: true, oidc: false, email_code: false };
    renderWithProviders(<TestApp />, { route: "/protected", principal: null });

    await screen.findByTestId("login-email");
    expect(screen.queryByTestId("login-oidc")).not.toBeInTheDocument();
  });

  it("shows only the Okta button in oidc mode", async () => {
    modes = { standalone: false, oidc: true, email_code: false };
    renderWithProviders(<TestApp />, { route: "/protected", principal: null });

    expect(await screen.findByTestId("login-oidc")).toBeInTheDocument();
    expect(screen.queryByTestId("login-email")).not.toBeInTheDocument();
  });

  it("shows both in both mode", async () => {
    modes = { standalone: true, oidc: true, email_code: false };
    renderWithProviders(<TestApp />, { route: "/protected", principal: null });

    expect(await screen.findByTestId("login-email")).toBeInTheDocument();
    expect(await screen.findByTestId("login-oidc")).toBeInTheDocument();
  });

  /**
   * DD-41 4.3: the login page shows the tile plus the wordmark, and nothing else.
   *
   * A locator assertion, not a screenshot, and deliberately so. `toHaveScreenshot` runs at
   * maxDiffPixelRatio 0.001, about 1,024 pixels on a 1280x800 shot, which is more ink than a
   * heading holds: renaming the product changed this exact `<h1>` and all 38 baselines still
   * passed, leaving a committed baseline of the old name. A passing visual suite is evidence
   * about layout only.
   */
  it("leads with the wordmark lockup", async () => {
    modes = { standalone: true, oidc: false, email_code: false };
    renderWithProviders(<TestApp />, { route: "/protected", principal: null });

    const heading = await screen.findByRole("heading", { level: 1 });
    expect(heading).toHaveTextContent(/^Glosswork$/);
    // The tile is decorative beside its own name, so it carries an empty alt. Compare against
    // the imported asset rather than a filename: Vite inlines a small SVG as a data URI, and
    // the rule that matters is that the mark is the committed file and never redrawn in a
    // component (web/src/brand/README.md).
    const tile = heading.querySelector("img");
    expect(tile).not.toBeNull();
    expect(tile?.getAttribute("src")).toBe(tileUrl);
    expect(tile?.getAttribute("alt")).toBe("");
  });

  describe("sign-in by emailed code (change 9)", () => {
    function useCodes() {
      modes = { standalone: false, oidc: false, email_code: true };
    }

    it("asks for an email, shows the server's sentence verbatim, and signs in with the code", async () => {
      useCodes();
      const user = userEvent.setup();
      renderWithProviders(<TestApp />, { route: "/protected", principal: null });

      await user.type(await screen.findByTestId("code-email"), "ada@example.com");
      expect(screen.queryByTestId("login-password")).not.toBeInTheDocument();
      await user.click(screen.getByTestId("code-send"));

      expect(await screen.findByTestId("code-sent")).toHaveTextContent(REQUEST_MESSAGE);
      await user.type(screen.getByTestId("code-value"), sentCodes["ada@example.com"]);
      await user.click(screen.getByTestId("code-submit"));

      expect(await screen.findByText("Protected content")).toBeInTheDocument();
    });

    it("renders the server's one failure message for a wrong code", async () => {
      useCodes();
      const user = userEvent.setup();
      renderWithProviders(<TestApp />, { route: "/protected", principal: null });

      await user.type(await screen.findByTestId("code-email"), "ada@example.com");
      await user.click(screen.getByTestId("code-send"));
      await user.type(await screen.findByTestId("code-value"), "999999");
      await user.click(screen.getByTestId("code-submit"));

      expect(await screen.findByTestId("login-error")).toHaveTextContent(VERIFY_FAILURE);
      expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
    });

    it("sends another code, and the newest one signs in", async () => {
      useCodes();
      const user = userEvent.setup();
      renderWithProviders(<TestApp />, { route: "/protected", principal: null });

      await user.type(await screen.findByTestId("code-email"), "ada@example.com");
      await user.click(screen.getByTestId("code-send"));
      await screen.findByTestId("code-value");
      await user.click(screen.getByTestId("code-resend"));
      await vi.waitFor(() => expect(codeRequests).toBe(2));
      await user.type(screen.getByTestId("code-value"), sentCodes["ada@example.com"]);
      await user.click(screen.getByTestId("code-submit"));

      expect(await screen.findByText("Protected content")).toBeInTheDocument();
    });

    it("shows no form at all while the modes are loading, so no password form flashes", async () => {
      let release: () => void = () => {};
      const held = new Promise<void>((resolve) => {
        release = resolve;
      });
      useCodes();
      server.use(
        http.get("/api/v1/auth/modes", async () => {
          await held;
          return HttpResponse.json(modes);
        }),
      );
      renderWithProviders(<TestApp />, { route: "/protected", principal: null });

      await screen.findByRole("heading", { level: 1 });
      expect(screen.queryByTestId("login-email")).not.toBeInTheDocument();
      expect(screen.queryByTestId("login-password")).not.toBeInTheDocument();
      expect(screen.queryByTestId("code-email")).not.toBeInTheDocument();
      release();
      expect(await screen.findByTestId("code-email")).toBeInTheDocument();
      expect(screen.queryByTestId("login-password")).not.toBeInTheDocument();
    });
  });

  /**
   * Change 57: a workspace that does not answer `auth/modes` once used to leave the page with
   * the wordmark alone, no form, no message and no way on but a reload. Each test names the
   * letter it has in the plan's checklist, step 2.
   */
  describe("when the workspace cannot be reached (change 57)", () => {
    const UNREACHABLE = "We could not reach your workspace.";
    const CODE_MODES = { standalone: false, oidc: false, email_code: true };
    let modesCalls = 0;
    let modesAnswer: () => Promise<Response> | Response = () => HttpResponse.json(CODE_MODES);

    function serveModes() {
      server.use(
        http.get("/api/v1/auth/modes", () => {
          modesCalls += 1;
          return modesAnswer();
        }),
      );
    }

    const failWith = (status: number) => () =>
      HttpResponse.json(
        { error: { code: "unavailable", message: "origin", details: {} } },
        { status },
      );
    const hang = () => new Promise<Response>(() => {});

    /** Advances the faked clock and lets React and TanStack Query settle inside `act`. */
    async function advance(ms: number) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(ms);
      });
    }

    function noForm() {
      expect(screen.queryByTestId("code-email")).not.toBeInTheDocument();
      expect(screen.queryByTestId("login-email")).not.toBeInTheDocument();
      expect(screen.queryByTestId("login-oidc")).not.toBeInTheDocument();
    }

    afterEach(() => {
      vi.useRealTimers();
      modesCalls = 0;
      modesAnswer = () => HttpResponse.json(CODE_MODES);
    });

    it("(a) says the workspace could not be reached and offers Try again, with no form", async () => {
      modesAnswer = failWith(525);
      serveModes();
      renderWithProviders(<TestApp />, { route: "/protected", principal: null });

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "We could not reach your workspace. It may still be starting up. This usually takes a few seconds.",
      );
      expect(screen.getByRole("button", { name: "Try again" })).toBeEnabled();
      noForm();
    });

    it("(b) Try again brings up the sign-in form in place once the workspace answers", async () => {
      modesAnswer = failWith(525);
      serveModes();
      const user = userEvent.setup();
      renderWithProviders(<TestApp />, { route: "/protected", principal: null });

      const retry = await screen.findByRole("button", { name: "Try again" });
      modesAnswer = () => HttpResponse.json(CODE_MODES);
      await user.click(retry);

      expect(await screen.findByTestId("code-email")).toBeInTheDocument();
      expect(screen.queryByText(UNREACHABLE)).not.toBeInTheDocument();
      expect(modesCalls).toBe(2);
      // The same rendered tree, still the sign-in page: no navigation and no reload.
      expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/^Glosswork$/);
      expect(screen.queryByText("Protected content")).not.toBeInTheDocument();
    });

    it("(c) a request that never answers becomes the same message after the timeout", async () => {
      vi.useFakeTimers();
      modesAnswer = hang;
      serveModes();
      renderWithProviders(<TestApp />, { route: "/protected", principal: null });

      await advance(AUTH_MODES_TIMEOUT_MS - 500);
      expect(screen.queryByText(UNREACHABLE)).not.toBeInTheDocument();
      await advance(1000);
      expect(screen.getByRole("alert")).toHaveTextContent(UNREACHABLE);
      expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
      noForm();
    });

    it("(d) brings up the form on its own once the workspace answers, with no click", async () => {
      vi.useFakeTimers();
      modesAnswer = failWith(525);
      serveModes();
      renderWithProviders(<TestApp />, { route: "/protected", principal: null });

      await advance(100);
      expect(screen.getByRole("alert")).toHaveTextContent(UNREACHABLE);
      modesAnswer = () => HttpResponse.json(CODE_MODES);
      await advance(AUTH_MODES_RETRY_INTERVAL_MS);

      expect(screen.getByTestId("code-email")).toBeInTheDocument();
      expect(screen.queryByText(UNREACHABLE)).not.toBeInTheDocument();
      expect(modesCalls).toBe(2);
    });

    it("(e) does not retry on its own an error that waiting cannot fix", async () => {
      vi.useFakeTimers();
      modesAnswer = failWith(404);
      serveModes();
      renderWithProviders(<TestApp />, { route: "/protected", principal: null });

      await advance(100);
      expect(screen.getByRole("alert")).toHaveTextContent(UNREACHABLE);
      expect(screen.getByRole("button", { name: "Try again" })).toBeEnabled();
      await advance(10_000);
      expect(modesCalls).toBe(1);
    });

    it("(f) leaves Try again enabled while an automatic retry is in flight", async () => {
      vi.useFakeTimers();
      modesAnswer = failWith(525);
      serveModes();
      renderWithProviders(<TestApp />, { route: "/protected", principal: null });

      await advance(100);
      expect(screen.getByRole("alert")).toHaveTextContent(UNREACHABLE);
      modesAnswer = hang;
      await advance(AUTH_MODES_RETRY_INTERVAL_MS + 100);

      expect(modesCalls).toBe(2);
      expect(screen.getByRole("button", { name: "Try again" })).toBeEnabled();
      // The message stays up while a retry runs: TanStack Query returns a query with no data
      // to `pending` for every fetch, and the page once went blank for the length of each one.
      expect(screen.getByRole("alert")).toHaveTextContent(UNREACHABLE);

      // A retry the person starts is the one that greys the button out.
      // `fireEvent` rather than `userEvent`, whose own delays wait on the faked clock.
      fireEvent.click(screen.getByRole("button", { name: "Try again" }));
      await advance(100);
      expect(screen.getByRole("button", { name: "Trying…" })).toBeDisabled();
      expect(screen.getByRole("alert")).toHaveTextContent(UNREACHABLE);
    });

    it("(g) stops retrying on its own after the last automatic attempt", async () => {
      vi.useFakeTimers();
      modesAnswer = failWith(503);
      serveModes();
      renderWithProviders(<TestApp />, { route: "/protected", principal: null });

      await advance(100);
      for (let attempt = 0; attempt < AUTH_MODES_MAX_AUTO_RETRIES; attempt += 1) {
        await advance(AUTH_MODES_RETRY_INTERVAL_MS);
      }
      expect(modesCalls).toBe(1 + AUTH_MODES_MAX_AUTO_RETRIES);
      await advance(10_000);
      expect(modesCalls).toBe(1 + AUTH_MODES_MAX_AUTO_RETRIES);
      expect(screen.getByRole("button", { name: "Try again" })).toBeEnabled();
    });
  });
});

describe("LoginPage reached from a consent screen (change 61, C6)", () => {
  function ConsentApp() {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route
          path="/workspace/connect/:requestId"
          element={
            <RequireAuth>
              <ProtectedPage />
            </RequireAuth>
          }
        />
      </Routes>
    );
  }

  it("names the app and says only invited people can connect", async () => {
    renderWithProviders(<ConsentApp />, {
      route: "/workspace/connect/abc?app=claude",
      principal: null,
    });
    const line = await screen.findByTestId("login-connecting");
    expect(line).toHaveTextContent(
      "You are signing in to connect Claude. Only people this workspace has invited can connect.",
    );
    expect(line).not.toHaveTextContent("If no code arrives");
  });

  it("adds the invitation sentence on an emailed-code workspace", async () => {
    modes = { standalone: false, oidc: false, email_code: true };
    renderWithProviders(<ConsentApp />, {
      route: "/workspace/connect/abc?app=chatgpt",
      principal: null,
    });
    expect(await screen.findByTestId("login-connecting")).toHaveTextContent(
      "You are signing in to connect ChatGPT. Only people this workspace has invited can connect. If no code arrives, ask a workspace administrator to invite this address.",
    );
  });

  it("says nothing of the kind when reached from anywhere else", async () => {
    renderWithProviders(<TestApp />, { route: "/protected", principal: null });
    await screen.findByTestId("login-submit");
    expect(screen.queryByTestId("login-connecting")).not.toBeInTheDocument();
  });

  it("passes the consent screen's path to the OIDC start", async () => {
    modes = { standalone: false, oidc: true, email_code: false };
    renderWithProviders(<ConsentApp />, {
      route: "/workspace/connect/abc_1?app=claude",
      principal: null,
    });
    const button = await screen.findByTestId("login-oidc");
    // Swapped only once the page has rendered: the fetches before it resolve against it.
    const original = window.location;
    const assigned: string[] = [];
    Object.defineProperty(window, "location", {
      configurable: true,
      value: {
        set href(url: string) {
          assigned.push(url);
        },
      },
    });
    try {
      fireEvent.click(button);
      expect(assigned).toEqual([
        "/api/v1/auth/oidc/start?return_to=%2Fworkspace%2Fconnect%2Fabc_1",
      ]);
    } finally {
      Object.defineProperty(window, "location", { configurable: true, value: original });
    }
  });
});
