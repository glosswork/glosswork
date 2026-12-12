/**
 * Typed wrappers over the auth surface (`src/glosswork/routes/auth.py`): login,
 * logout, and which login methods this deployment offers. The OIDC leg of the flow is a
 * plain browser navigation (`window.location.href`), not a fetch call, so it has no wrapper
 * here — the provider's redirect and the callback are not something this SPA's own router
 * ever sees.
 */
import { apiRequest } from "./client";
import type { PrincipalRole, Scope } from "./principals";

/** `GET /api/v1/me` and `POST /api/v1/auth/login`'s response (`envelopes.py::me_doc`): the
 * calling principal plus the credential's scope and auth method.
 *
 * `auth_provider` is **required**, not optional: `me_doc` always
 * carries it for a `user`-type principal, and making it required here means a hand-built test
 * fixture that omits it fails typecheck instead of silently taking the OIDC branch of
 * `PasswordPanel`, which reads `null` and `"oidc"` the same way (no local password to change). */
export interface CurrentPrincipal {
  id: string;
  display_name: string;
  email: string | null;
  type: "user" | "service_account";
  role: PrincipalRole;
  scope: Scope;
  auth_method: "session" | "pat";
  auth_provider: "local" | "oidc" | null;
}

/** `GET /api/v1/auth/modes`. `email_code` is true on a hosted workspace that signs people in
 * by emailed code (change 9); `standalone` is then false, because password sign-in is off. */
export interface AuthModes {
  standalone: boolean;
  oidc: boolean;
  email_code: boolean;
}

/** `POST /api/v1/auth/code/request`: always the same sentence, whatever the address. */
export interface CodeRequestAnswer {
  message: string;
}

export function getCurrentPrincipal(): Promise<CurrentPrincipal> {
  return apiRequest<CurrentPrincipal>("/me");
}

/**
 * How long `getAuthModes` waits before giving up (change 57). A request that never answers
 * otherwise left the sign-in page with no form, no message and no way on. Eight seconds is a
 * judgement, not a measurement: a hosted workspace's wake time is not measured (the plan's F9).
 * Too short costs one extra cycle, since the abandoned request has still woken the workspace.
 */
export const AUTH_MODES_TIMEOUT_MS = 8000;

/**
 * `GET /api/v1/auth/modes`, abandoned after `AUTH_MODES_TIMEOUT_MS`.
 *
 * Takes TanStack Query's context so the query's own cancellation still reaches the request.
 * The timeout is an `AbortController` and a `setTimeout` rather than `AbortSignal.timeout` and
 * `AbortSignal.any`: the first does not advance under Vitest's fake timers, so the timeout
 * could not be tested, and the second is missing from Safari before 17.4 (the plan's F8).
 */
export function getAuthModes({ signal }: { signal?: AbortSignal } = {}): Promise<AuthModes> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  const timer = setTimeout(abort, AUTH_MODES_TIMEOUT_MS);
  if (signal?.aborted) {
    abort();
  } else {
    signal?.addEventListener("abort", abort, { once: true });
  }
  return apiRequest<AuthModes>("/auth/modes", { signal: controller.signal }).finally(() => {
    clearTimeout(timer);
    signal?.removeEventListener("abort", abort);
  });
}

export function login(email: string, password: string): Promise<CurrentPrincipal> {
  return apiRequest<CurrentPrincipal>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

/** Ask for a sign-in code. The answer never says whether the address can sign in. */
export function requestSignInCode(email: string): Promise<CodeRequestAnswer> {
  return apiRequest<CodeRequestAnswer>("/auth/code/request", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

/** Sign in with an emailed code; answers exactly as `login` does. */
export function verifySignInCode(email: string, code: string): Promise<CurrentPrincipal> {
  return apiRequest<CurrentPrincipal>("/auth/code/verify", {
    method: "POST",
    body: JSON.stringify({ email, code }),
  });
}

export function logout(): Promise<void> {
  return apiRequest<void>("/auth/session", { method: "DELETE" });
}

/** `POST /api/v1/me/password`: a signed-in person's own password change.
 * Session-only and current-password-gated at the service; this wrapper carries no logic
 * of its own, only the shape of the request. */
export function changeOwnPassword(
  currentPassword: string,
  newPassword: string,
): Promise<CurrentPrincipal> {
  return apiRequest<CurrentPrincipal>("/me/password", {
    method: "POST",
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });
}

/** Navigates the whole browser to the OIDC authorization redirect (FR-I1). Not a fetch call:
 * the provider's login page and the callback's own redirect are outside this SPA's router.
 *
 * `returnTo` is a consent screen's path (change 61). The server accepts only that shape, and
 * only with `GW_OAUTH_ENABLED` on, and returns there after sign-in instead of to `/`. */
export function startOidcLogin(returnTo?: string): void {
  const query = returnTo ? `?return_to=${encodeURIComponent(returnTo)}` : "";
  window.location.href = `/api/v1/auth/oidc/start${query}`;
}
