/**
 * The show-once dialog for a newly minted personal access token (FR-I4), shared by Setup's mint
 * form and first run's one-click token (change 57), so the warning and the copy are the same
 * words wherever a token is made.
 */
import { useState } from "react";
import type { MintedAccessTokenDoc } from "../api/accessTokens";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";

/** Shows the plaintext exactly once. There is no subsequent read that could re-fetch it, by
 * construction of the API. **The caller owns the other copy**: the mutation that minted it holds
 * the response until it is reset, so `onDismiss` must call the mutation's `reset()`, and the
 * mutation is declared with `gcTime: 0` so nothing keeps it after that (change 57, F4). */
export function MintedTokenDialog({
  token,
  onDismiss,
}: {
  token: MintedAccessTokenDoc;
  onDismiss: () => void;
}) {
  const [copyError, setCopyError] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(token.token);
      setCopyError(false);
    } catch {
      setCopyError(true);
    }
  }

  return (
    <Dialog label="New access token" data-testid="minted-token-dialog" onCancel={onDismiss}>
      <h2 className="mb-1 text-lg font-semibold text-ink">New access token</h2>
      <p className="mb-3 max-w-md text-sm text-ink-2">
        You will not see this token again. Copy it now and store it somewhere safe.
      </p>
      <code
        data-testid="minted-token-plaintext"
        className="block max-w-md break-all rounded-ctl border border-line-2 bg-ground px-2.5 py-1.5 font-mono text-xs text-ink"
      >
        {token.token}
      </code>
      <div className="mt-3 flex items-center gap-2">
        <Button type="button" variant="secondary" onClick={() => void handleCopy()}>
          Copy to clipboard
        </Button>
        <Button type="button" variant="primary" onClick={onDismiss}>
          Done
        </Button>
      </div>
      {copyError && (
        <p role="alert" className="mt-2 text-xs text-bad">
          Could not copy automatically; copy it manually.
        </p>
      )}
    </Dialog>
  );
}
