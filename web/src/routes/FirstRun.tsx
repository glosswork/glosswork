/**
 * The first-run screen (`docs/DESIGN.md` 8.5): what `/` renders on a workspace that holds
 * nothing yet. Stills: `docs/design/counterpart-firstrun-light.png` and its dark twin.
 *
 * The screen exists because the activation metric is time-to-first-record and a bare empty
 * state -- "No object types have been created yet." in a dashed box -- offers nothing to do and
 * no way to do it. What it offers instead is a prompt: the product's premise is that an
 * agent builds the schema, so the first screen hands the operator the sentence that starts that.
 *
 * **Two things about it are deliberate departures from the still, recorded rather than silent.**
 * The still's footer also offers "Start with a template", and no template gallery exists.
 * And the still is framed without a sidebar, while every other still has one; this renders
 * inside the shell like every other route, because the theme control and sign-out live there and
 * nowhere else, and a second shell variant would need its own collapsed form below 960px.
 *
 * **Who sees it** is the role, not the empty list. See `IndexRoute`.
 *
 * **Three numbered steps** (change 57). The screen once handed over a prompt that said "with the
 * token I gave you" and offered no token, so a new customer met their first screen with no way
 * on. It now names each thing to do, in order: make an access token here (`useMintFirstToken`),
 * add Glosswork to the agent with this address and that token (how each agent does that is the
 * connection kit's subject, so the screen links to it rather than restating it), then paste the
 * prompt. The token is shown once, in the same dialog Setup uses, and never reaches the prompt.
 */
import { useState } from "react";
import { Link } from "react-router-dom";

import { useWorkspace } from "../hooks/useWorkspace";
import { MintedTokenDialog } from "../setup/MintedTokenDialog";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { fieldLabelClass, inputClass } from "../ui/classes";
import { PromptBlock } from "../ui/PromptBlock";
import { FIRST_RUN_PROMPT_MONO, firstRunPrompt, resolveMcpUrl } from "./mcpUrl";
import { useMintFirstToken } from "./useMintFirstToken";

/** The connection kit's section on adding a hosted workspace to Claude and others by address and
 * token. Public, and the one place that says how each agent is configured. */
export const CONNECTION_KIT_URL =
  "https://github.com/glosswork/glosswork-connect#what-connects-without-any-of-this";

const stepTitleClass = "font-semibold text-ink";

export function FirstRun() {
  const { data: workspace } = useWorkspace();
  // While the workspace read is in flight this composes from the origin, which is the same
  // answer the fallback gives and never a wrong one: the URL is replaced, not corrected, when
  // a deployment that declared a base URL answers.
  const mcpUrl = resolveMcpUrl(workspace?.mcp_url, window.location.origin);
  const prompt = firstRunPrompt(mcpUrl);

  return (
    <div className="mx-auto flex max-w-2xl flex-col items-center gap-6 px-6 py-16 text-center">
      {/* The second clause carries the agent colour because the sentence is addressed to an
          agent (docs/DESIGN.md 3; the reference stills sample to exactly --color-agent-ink in
          both themes). Split inside the heading, so it stays one accessible name. */}
      <h1 className="font-display text-5xl font-semibold tracking-tighter text-ink">
        What do you want to <span className="text-agent-ink">keep track of?</span>
      </h1>

      <p id="first-run-steps-lead" className="max-w-xl text-lg text-ink-2">
        Nothing is set up yet, and that is the point. Your agent builds it. Three steps:
      </p>

      <ol
        aria-label="Three steps"
        className="w-full list-decimal space-y-6 pl-6 text-left text-base text-ink-2 marker:font-semibold marker:text-ink"
      >
        <li>
          <span className={stepTitleClass}>Make an access token</span> for your agent.
          <FirstTokenStep />
        </li>
        <li>
          <span className={stepTitleClass}>Add Glosswork to your agent</span> with this address
          and that token.{" "}
          <a
            href={CONNECTION_KIT_URL}
            target="_blank"
            rel="noreferrer"
            className="text-human-ink underline-offset-2 hover:underline"
          >
            How to add it to Claude, Cursor and others
          </a>
          <CopyableAddress address={mcpUrl} />
        </li>
        <li>
          <span className={stepTitleClass}>Paste this into your agent.</span>
          <div className="mt-2">
            <PromptBlock text={prompt} mono={FIRST_RUN_PROMPT_MONO(mcpUrl)} />
          </div>
        </li>
      </ol>

      <p className="text-base text-ink-2">
        No agent yet? You can{" "}
        <Link to="/workspace/schema/new" className="text-human-ink underline-offset-2 hover:underline">
          set up a type by hand
        </Link>
        .
      </p>
    </div>
  );
}

/** Step 1 (Choice B1): one field and one button, then the show-once dialog. */
function FirstTokenStep() {
  const token = useMintFirstToken();

  if (token.made) {
    return (
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <p data-testid="first-run-token-made" className="text-ink">
          Token made. You can revoke it in{" "}
          <Link to="/workspace/setup" className="text-human-ink underline-offset-2 hover:underline">
            Setup
          </Link>
          .
        </p>
        <Button type="button" variant="quiet" onClick={token.makeAnother}>
          Make another
        </Button>
      </div>
    );
  }

  return (
    <>
      <form
        aria-label="Make an access token"
        className="mt-2 flex flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          token.make();
        }}
      >
        <label className="flex flex-col">
          <span className={fieldLabelClass}>Which agent is this for?</span>
          <input
            className={`${inputClass} w-48`}
            value={token.agent}
            required
            onChange={(event) => token.setAgent(event.target.value)}
          />
        </label>
        <Button
          type="submit"
          variant="primary"
          disabled={!token.canMint || token.pending || token.agent.trim() === ""}
        >
          Make token
        </Button>
      </form>
      {token.error && (
        <Alert
          tone="error"
          className="mt-2"
          title="Could not make the token."
          error={token.error}
        />
      )}
      {token.minted && <MintedTokenDialog token={token.minted} onDismiss={token.dismiss} />}
    </>
  );
}

/** Step 2's address, on its own line with its own Copy, so it can be pasted into a connector
 * dialog without picking it out of the prompt. */
function CopyableAddress({ address }: { address: string }) {
  const [copyFailed, setCopyFailed] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(address);
      setCopyFailed(false);
    } catch {
      setCopyFailed(true);
    }
  }

  return (
    <div className="mt-2">
      <div className="flex items-center gap-2 rounded-card border border-line-2 bg-surface px-3 py-2">
        <code data-testid="first-run-address" className="min-w-0 flex-1 break-all font-mono text-sm text-ink">
          {address}
        </code>
        <Button type="button" variant="secondary" onClick={() => void handleCopy()}>
          Copy address
        </Button>
      </div>
      {copyFailed && (
        <p role="alert" className="mt-2 text-sm text-bad">
          Could not copy automatically. Select the address and copy it by hand.
        </p>
      )}
    </div>
  );
}
