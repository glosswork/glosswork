/**
 * The sign-in page's read of `auth/modes`, with what the page needs when it fails (change 57):
 * whether the workspace could not be reached, a retry the person starts, and whether that retry
 * is running. The rules live here and in `authModesRetry.ts`, not in the page's render body
 * (AGENTS.md, non-negotiable 3).
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { getAuthModes, type AuthModes } from "../api/auth";
import { authModesRefetchInterval } from "./authModesRetry";

export interface AuthModesState {
  modes: AuthModes | undefined;
  /** A request has failed and there is no answer to show a form from. It stays true while a
   * retry runs: TanStack Query puts a query with no data back to `pending` for every fetch,
   * error included, so `isError` alone would blank the page for the length of each retry. */
  unreachable: boolean;
  /** True only while a retry the person started runs, never for an automatic one: an
   * automatic retry is in flight much of the time, and the button would be greyed out with
   * it (the plan's F7). */
  retrying: boolean;
  retry: () => Promise<void>;
}

export function useAuthModes(): AuthModesState {
  const query = useQuery({
    queryKey: ["auth-modes"],
    queryFn: getAuthModes,
    refetchInterval: authModesRefetchInterval,
  });
  const [retrying, setRetrying] = useState(false);

  async function retry() {
    setRetrying(true);
    try {
      await query.refetch();
    } finally {
      setRetrying(false);
    }
  }

  return {
    modes: query.data,
    unreachable: query.data === undefined && query.errorUpdateCount > 0,
    retrying,
    retry,
  };
}
