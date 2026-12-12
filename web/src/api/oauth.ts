/**
 * Typed wrappers over the sign-in connection routes (change 61, `src/glosswork/routes/oauth.py`):
 * the consent screen's read and decision, and the Connected apps list.
 *
 * These routes exist only on a workspace with `GW_OAUTH_ENABLED` on. Elsewhere they answer
 * `404`, which the Connected apps panel reads as "not offered here" and renders nothing.
 */
import { apiRequest } from "./client";

export interface OAuthClientDoc {
  /** `claude` or `chatgpt`: the agent label its writes carry. */
  label: string;
  name: string;
  host: string;
}

/** `GET /api/v1/oauth/requests/{id}`: what the consent screen shows. */
export interface ConnectionRequestDoc {
  request_id: string;
  client: OAuthClientDoc;
  principal: { id: string; display_name: string; email: string | null };
  workspace_name: string | null;
  expires_at: string;
}

/** One connected app (`GET /api/v1/oauth/grants`). */
export interface ConnectedAppDoc {
  id: string;
  client: OAuthClientDoc;
  principal: { id: string; display_name: string | null; email: string | null };
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export function getConnectionRequest(requestId: string): Promise<ConnectionRequestDoc> {
  return apiRequest<ConnectionRequestDoc>(`/oauth/requests/${encodeURIComponent(requestId)}`);
}

/** Connect or Cancel. Answers the address the browser goes to next, which is the app's own
 * page, so the caller navigates the whole window there rather than routing. */
export function decideConnectionRequest(
  requestId: string,
  approve: boolean,
  principalId: string,
): Promise<{ redirect_to: string }> {
  return apiRequest<{ redirect_to: string }>(
    `/oauth/requests/${encodeURIComponent(requestId)}/decision`,
    { method: "POST", body: JSON.stringify({ approve, principal_id: principalId }) },
  );
}

/** The caller's own connected apps, or with `everyone` every person's (administrators only). */
export function listConnectedApps(everyone = false): Promise<ConnectedAppDoc[]> {
  const query = everyone ? "?everyone=true" : "";
  return apiRequest<{ grants: ConnectedAppDoc[] }>(`/oauth/grants${query}`).then(
    (response) => response.grants,
  );
}

export function disconnectApp(id: string): Promise<ConnectedAppDoc> {
  return apiRequest<ConnectedAppDoc>(`/oauth/grants/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

/** The app named on the sign-in page (C6), from the consent screen's `?app=` hint. The hint
 * grants nothing; an unknown value reads as "an app". */
export function appNameFromHint(hint: string | null): string {
  if (hint === "claude") return "Claude";
  if (hint === "chatgpt") return "ChatGPT";
  return "an app";
}

/** The consent screen's address, as the server's OIDC `return_to` accepts it. */
export const CONSENT_PATH_PATTERN = /^\/workspace\/connect\/[A-Za-z0-9_-]{1,64}$/;
