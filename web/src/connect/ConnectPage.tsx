/**
 * `/workspace/connect/:requestId` (change 61): the consent screen Claude or ChatGPT sends a
 * person to when they click Connect. It names the app, the person and what Connect does (C1),
 * and it is shown on every connection, even when the person already has one, because it is the
 * only defence against a connection request someone else started.
 *
 * It stands outside the shell, like the sign-in page: the person arrived from another app and
 * leaves for it again, so the sidebar would only be somewhere to wander off to. `RequireAuth`
 * still guards it, so a signed-out person signs in first and comes back here.
 *
 * Connect and Cancel are an ordinary `fetch` carrying `X-GW-CSRF` (DD-10). The answer names the
 * app's own address, and the screen sends the whole window there: a `302` answering a `fetch`
 * would be followed cross-origin and fail.
 */
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import {
  decideConnectionRequest,
  getConnectionRequest,
  type ConnectionRequestDoc,
} from "../api/oauth";
import { serverMessage } from "../auth/errorMessage";
import { Wordmark } from "../brand/Wordmark";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { Spinner } from "../ui/Spinner";
import { EXPIRED_MESSAGE, leaveFor } from "./consent";

function Consent({ request }: { request: ConnectionRequestDoc }) {
  const [leaving, setLeaving] = useState(false);
  const decide = useMutation({
    mutationFn: (approve: boolean) =>
      decideConnectionRequest(request.request_id, approve, request.principal.id),
    onSuccess: ({ redirect_to }) => {
      setLeaving(true);
      leaveFor.go(redirect_to);
    },
  });

  const app = request.client.name;
  const workspace = request.workspace_name ?? "this workspace";
  const person = request.principal.email
    ? `${request.principal.display_name} (${request.principal.email})`
    : request.principal.display_name;
  const busy = decide.isPending || leaving;

  return (
    <div className="space-y-4" data-testid="connect-consent">
      <h1 className="text-center font-display text-xl font-semibold text-ink">
        Connect {app} to {workspace}?
      </h1>
      <p className="text-base text-ink-2">
        {app} ({request.client.host}) is asking to work in {workspace} as you, {person}. It can do
        what you can do here, on the lists you have access to, and its changes show your name,
        marked as made with {app}. You can disconnect it at any time on the Setup page.
      </p>
      <p
        className="rounded-card border border-line bg-ground px-3 py-2 text-base text-ink"
        data-testid="connect-warning"
      >
        Connect only if you clicked Connect in {app} yourself just now. If someone sent you this
        link, click Cancel.
      </p>
      {decide.isError && (
        <Alert tone="error" title={serverMessage(decide.error, EXPIRED_MESSAGE)} />
      )}
      <div className="flex gap-2">
        <Button
          type="button"
          variant="primary"
          className="flex-1 justify-center"
          data-testid="connect-approve"
          disabled={busy}
          onClick={() => decide.mutate(true)}
        >
          Connect
        </Button>
        <Button
          type="button"
          variant="secondary"
          className="flex-1 justify-center"
          data-testid="connect-cancel"
          disabled={busy}
          onClick={() => decide.mutate(false)}
        >
          Cancel
        </Button>
      </div>
      <p className="text-center text-xs text-ink-2">
        After you connect, you go back to {request.client.host}.
      </p>
    </div>
  );
}

export function ConnectPage() {
  const { requestId = "" } = useParams();
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["oauth-request", requestId],
    queryFn: () => getConnectionRequest(requestId),
    retry: false,
    // A consent request is read once; refetching on focus would only ever turn it into C8
    // after it was decided.
    refetchOnWindowFocus: false,
    gcTime: 0,
  });

  return (
    <div className="flex min-h-screen items-center justify-center bg-ground px-4">
      <div className="w-full max-w-md rounded-card border border-line bg-surface p-6 shadow-sm">
        <div className="mb-4 flex justify-center">
          <Wordmark size={40} />
        </div>
        {isLoading && <Spinner label="Loading the connection request..." />}
        {isError && (
          <p role="alert" data-testid="connect-expired" className="text-base text-ink-2">
            {serverMessage(error, EXPIRED_MESSAGE)}
          </p>
        )}
        {data && <Consent request={data} />}
      </div>
    </div>
  );
}
