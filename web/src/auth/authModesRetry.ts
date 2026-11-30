/**
 * When the sign-in page asks `auth/modes` again on its own (change 57).
 *
 * A workspace that did not answer used to leave the page with the wordmark alone. The page now
 * says so and offers Try again, and while the failure is one that waiting can fix it also asks
 * again every `AUTH_MODES_RETRY_INTERVAL_MS`, so a workspace that was still starting brings up
 * its form with no click. TanStack Query never runs two fetches of one query at once, so a tab
 * sends at most one request per interval, and none while it is hidden
 * (`refetchIntervalInBackground` stays false).
 */
import type { Query } from "@tanstack/react-query";
import { ApiError } from "../api/client";
import type { AuthModes } from "../api/auth";

export const AUTH_MODES_RETRY_INTERVAL_MS = 5000;

/** Automatic attempts after the first failure, two minutes at the interval above. After that
 * the page stops asking and leaves the Try again button (the plan's F7). */
export const AUTH_MODES_MAX_AUTO_RETRIES = 24;

/**
 * Whether waiting could fix this failure: no response at all (`fetch` rejects with a
 * `TypeError`), the timeout (an `AbortError`), or a status of 500 or above, which is what an
 * edge answers for an origin that is not up yet (Cloudflare's 525 among them). A 4xx is an
 * answer, and asking again will not change it.
 */
export function waitingCanFix(error: unknown): boolean {
  if (error instanceof ApiError) {
    return error.status >= 500;
  }
  if (error instanceof TypeError) {
    return true;
  }
  return (error as { name?: unknown } | null)?.name === "AbortError";
}

/** The `refetchInterval` for the sign-in page's `auth-modes` query. */
export function authModesRefetchInterval(query: Query<AuthModes, Error>): number | false {
  const { status, data, error, errorUpdateCount } = query.state;
  if (status !== "error" || data !== undefined || !waitingCanFix(error)) {
    return false;
  }
  // `errorUpdateCount` counts the first failure too, so the last automatic attempt is the one
  // that brings it to 1 + AUTH_MODES_MAX_AUTO_RETRIES.
  return errorUpdateCount <= AUTH_MODES_MAX_AUTO_RETRIES ? AUTH_MODES_RETRY_INTERVAL_MS : false;
}
