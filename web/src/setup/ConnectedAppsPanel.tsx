/**
 * The Connected apps card on `/workspace/setup` (change 61, C9): the apps a person connected by
 * signing in (Claude, ChatGPT), with Disconnect. An administrator sees a second card with
 * everyone's, naming the person, and can disconnect any.
 *
 * **Rendered only where the workspace offers sign-in connections.** The list route exists only
 * with `GW_OAUTH_ENABLED` on and answers `404` otherwise, which this card reads as "not offered
 * here" and renders nothing, so a workspace without it shows the Setup page it showed before.
 *
 * Disconnecting stops the app at once: the server revokes the connection and every access
 * token minted under it in one transaction.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../api/client";
import { disconnectApp, listConnectedApps, type ConnectedAppDoc } from "../api/oauth";
import { Alert } from "../ui/Alert";
import { Hand } from "../ui/Avatar";
import { Button } from "../ui/Button";
import { Card, cardHeadingClass } from "../ui/Card";
import { EmptyState } from "../ui/EmptyState";
import { Spinner } from "../ui/Spinner";
import { formatTimestamp } from "../ui/datetime";
import { btnSmClass } from "../ui/classes";
import {
  cardTableWrapClass,
  rowClass,
  tableClass,
  tdClass,
  thClass,
  timeCellClass,
} from "../ui/tableClasses";

const OWN_KEY = ["oauth-grants", "own"] as const;
const EVERYONE_KEY = ["oauth-grants", "everyone"] as const;

function notOffered(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

function AppRow({
  app,
  showPerson,
  onDisconnect,
}: {
  app: ConnectedAppDoc;
  showPerson: boolean;
  onDisconnect: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  return (
    <tr data-testid={`connected-app-${app.id}`} className={rowClass}>
      <td className={tdClass}>{app.client.name}</td>
      {showPerson && (
        <td className={tdClass}>
          <Hand
            principal={
              app.principal.display_name
                ? { display_name: app.principal.display_name, type: "user" }
                : undefined
            }
            fallbackId={app.principal.id}
            size="row"
          />
        </td>
      )}
      <td className={`${tdClass} ${timeCellClass} text-ink-2`}>
        {formatTimestamp(app.created_at)}
      </td>
      <td className={`${tdClass} ${timeCellClass} text-ink-2`}>
        {app.last_used_at ? formatTimestamp(app.last_used_at) : "never"}
      </td>
      <td className={`${tdClass} text-right`}>
        {confirming ? (
          <span className="inline-flex items-center gap-2 text-xs text-ink-2">
            <span>
              Disconnect {app.client.name}? It stops working at once, and you can connect it again
              from the app.
            </span>
            <Button
              type="button"
              variant="danger"
              className={btnSmClass}
              onClick={() => {
                onDisconnect();
                setConfirming(false);
              }}
            >
              Confirm disconnect
            </Button>
            <Button
              type="button"
              variant="quiet"
              className={btnSmClass}
              onClick={() => setConfirming(false)}
            >
              Cancel
            </Button>
          </span>
        ) : (
          <Button
            type="button"
            variant="danger"
            className={btnSmClass}
            onClick={() => setConfirming(true)}
          >
            Disconnect
          </Button>
        )}
      </td>
    </tr>
  );
}

function AppsTable({
  apps,
  showPerson,
  onDisconnect,
}: {
  apps: ConnectedAppDoc[];
  showPerson: boolean;
  onDisconnect: (id: string) => void;
}) {
  return (
    <div className={cardTableWrapClass}>
      <table className={tableClass}>
        <thead>
          <tr>
            <th className={thClass}>App</th>
            {showPerson && <th className={thClass}>Person</th>}
            <th className={thClass}>Connected</th>
            <th className={thClass}>Last used</th>
            <th className={thClass} aria-label="Actions" />
          </tr>
        </thead>
        <tbody>
          {apps.map((app) => (
            <AppRow
              key={app.id}
              app={app}
              showPerson={showPerson}
              onDisconnect={() => onDisconnect(app.id)}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ConnectedAppsPanel({ isAdmin }: { isAdmin: boolean }) {
  const queryClient = useQueryClient();
  const own = useQuery({ queryKey: OWN_KEY, queryFn: () => listConnectedApps(), retry: false });
  const everyone = useQuery({
    queryKey: EVERYONE_KEY,
    queryFn: () => listConnectedApps(true),
    retry: false,
    enabled: isAdmin && own.isSuccess,
  });
  const disconnect = useMutation({
    mutationFn: (id: string) => disconnectApp(id),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["oauth-grants"] }),
  });

  if (notOffered(own.error)) return null;

  return (
    <>
      <Card
        label="Connected apps"
        heading={<h2 className={cardHeadingClass}>Connected apps</h2>}
        hint="Yours alone"
      >
        <div className="space-y-3 p-3.5">
          {own.isLoading && <Spinner label="Loading connected apps..." />}
          {own.isError && <Alert tone="error" title="Could not load connected apps." />}
          {disconnect.isError && (
            <Alert tone="error" title="Could not disconnect the app." error={disconnect.error} />
          )}
          {own.data && own.data.length === 0 && (
            <EmptyState
              title="No apps are connected with your sign-in. When you connect Claude or ChatGPT, it shows here."
              bordered={false}
            />
          )}
          {own.data && own.data.length > 0 && (
            <AppsTable
              apps={own.data}
              showPerson={false}
              onDisconnect={(id) => disconnect.mutate(id)}
            />
          )}
        </div>
      </Card>
      {isAdmin && everyone.data && everyone.data.length > 0 && (
        <Card
          label="Everyone's connected apps"
          heading={<h2 className={cardHeadingClass}>Everyone's connected apps</h2>}
          hint="Administrators"
        >
          <div className="p-3.5">
            <AppsTable
              apps={everyone.data}
              showPerson
              onDisconnect={(id) => disconnect.mutate(id)}
            />
          </div>
        </Card>
      )}
    </>
  );
}
