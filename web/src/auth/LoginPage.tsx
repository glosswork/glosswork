/**
 * The login screen (FR-I1): a signed-out visitor lands here instead of a raw 401
 * (`RequireAuth`), picks a local password login or "Sign in with Okta" depending on
 * `GET /api/v1/auth/modes`, and on success is sent back to whatever route they originally
 * asked for (`location.state.from`, set by `RequireAuth`).
 *
 * A hosted workspace whose modes report `email_code` gets `CodeSignInForm` instead of the
 * password form (change 9). **While `modes` is loading the page renders no form at all**, so
 * a code workspace never flashes a password form it does not accept.
 *
 * **If `modes` cannot be read, the page says so** (change 57). It once drew the wordmark alone,
 * with no message and no way on but a reload, which is what a new hosted customer saw on
 * opening their workspace from its ready email. It now says the workspace could not be reached,
 * offers Try again, and asks again on its own while waiting could help (`useAuthModes`).
 *
 * **Reached from a consent screen** (change 61), it says which app the person is connecting and
 * that only invited people can connect (C6), and the OIDC button carries the screen's path so
 * the provider's callback returns there. Neither sentence says whether an address has an
 * account.
 */
import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate, type Location } from "react-router-dom";
import { ApiError } from "../api/client";
import { startOidcLogin } from "../api/auth";
import { appNameFromHint, CONSENT_PATH_PATTERN } from "../api/oauth";
import { Button } from "../ui/Button";
import { fieldErrorClass, fieldLabelClass, inputClass } from "../ui/classes";
import { useAuth } from "./useAuth";
import { Wordmark } from "../brand/Wordmark";
import { CodeSignInForm } from "./CodeSignInForm";
import { useAuthModes } from "./useAuthModes";

export function LoginPage() {
  const { status, login } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const { modes, unreachable, retrying, retry } = useAuthModes();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Already signed in (e.g. a stale tab navigated back here): go straight to the originally
  // requested route, or the home page.
  if (status === "authenticated") {
    const from = (location.state as { from?: Location } | null)?.from;
    return <Navigate to={from?.pathname ?? "/"} replace />;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(email, password);
      const from = (location.state as { from?: Location } | null)?.from;
      navigate(from?.pathname ?? "/", { replace: true });
    } catch (err) {
      // `AuthService` already makes the unknown-email and wrong-password branches
      // indistinguishable at the service layer; this renders whatever message the server sent
      // without adding a client-side distinction of its own.
      if (err instanceof ApiError) {
        try {
          const body = JSON.parse(err.body) as { error?: { message?: string } };
          setError(body.error?.message ?? "Sign-in failed. Check your email and password.");
        } catch {
          setError("Sign-in failed. Check your email and password.");
        }
      } else {
        setError("Sign-in failed. Check your email and password.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  function goOn() {
    const from = (location.state as { from?: Location } | null)?.from;
    navigate(from?.pathname ?? "/", { replace: true });
  }

  const from = (location.state as { from?: Location } | null)?.from;
  const connecting =
    from !== undefined && CONSENT_PATH_PATTERN.test(from.pathname)
      ? appNameFromHint(new URLSearchParams(from.search).get("app"))
      : null;

  const showCode = modes?.email_code === true;
  const showStandalone = modes?.standalone === true && !showCode;
  const showOidc = modes?.oidc === true;

  return (
    <div className="flex min-h-screen items-center justify-center bg-ground px-4">
      <div className="w-full max-w-sm rounded-card border border-line bg-surface p-6 shadow-sm">
        <h1 className="mb-4 flex justify-center">
          <Wordmark size={40} />
        </h1>

        {unreachable && (
          <div className="space-y-4 text-center">
            <p role="alert" data-testid="login-unreachable" className="text-base text-ink-2">
              <strong className="font-semibold text-ink">We could not reach your workspace.</strong>{" "}
              It may still be starting up. This usually takes a few seconds.
            </p>
            <Button
              type="button"
              variant="primary"
              className="w-full justify-center"
              data-testid="login-retry"
              disabled={retrying}
              onClick={() => void retry()}
            >
              {retrying ? "Trying…" : "Try again"}
            </Button>
          </div>
        )}

        {connecting !== null && modes && (
          <p data-testid="login-connecting" className="mb-4 text-center text-base text-ink-2">
            You are signing in to connect {connecting}. Only people this workspace has invited can
            connect.
            {showCode &&
              " If no code arrives, ask a workspace administrator to invite this address."}
          </p>
        )}

        {showCode && <CodeSignInForm onSignedIn={goOn} />}

        {showStandalone && (
          <form onSubmit={(event) => void handleSubmit(event)} aria-label="Sign in">
            <div className="mb-3">
              <label htmlFor="login-email" className={fieldLabelClass}>
                Email
              </label>
              <input
                id="login-email"
                data-testid="login-email"
                type="email"
                autoComplete="username"
                className={inputClass}
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
              />
            </div>
            <div className="mb-3">
              <label htmlFor="login-password" className={fieldLabelClass}>
                Password
              </label>
              <input
                id="login-password"
                data-testid="login-password"
                type="password"
                autoComplete="current-password"
                className={inputClass}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
              />
            </div>
            {error && (
              <p role="alert" data-testid="login-error" className={fieldErrorClass}>
                {error}
              </p>
            )}
            <Button
              type="submit"
              variant="primary"
              className="w-full justify-center"
              data-testid="login-submit"
              disabled={submitting}
            >
              {submitting ? "Signing in…" : "Sign in"}
            </Button>
          </form>
        )}

        {(showStandalone || showCode) && showOidc && (
          <p className="my-3 text-center text-xs text-ink-2">or</p>
        )}

        {showOidc && (
          <Button
            type="button"
            variant="secondary"
            className="w-full justify-center"
            data-testid="login-oidc"
            onClick={() => startOidcLogin(connecting !== null ? from?.pathname : undefined)}
          >
            Sign in with Okta
          </Button>
        )}
      </div>
    </div>
  );
}
