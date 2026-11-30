/**
 * First run's one-click token (change 57, Choice B1): the mutation and the scope choice, kept
 * out of `FirstRun`'s render body (AGENTS.md, non-negotiable 3).
 *
 * It mints through the same `POST /api/v1/access-tokens`, with the same session, as Setup's
 * form, so the server's ceilings are the boundary on both screens. What differs is the default:
 * the highest scope this person may mint (`highestMintableScope`, the rule Setup offers from),
 * because the prompt's job, building a type, needs `admin`; and no expiry, as approved. The
 * agent's name is the token's name and its agent label, which is the only way the writes of an
 * agent attached through a connector dialog are attributed to it.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { mintAccessToken, type MintedAccessTokenDoc } from "../api/accessTokens";
import { useAuth } from "../auth/useAuth";
import { accessTokensQueryKey } from "../setup/accessTokensQueryKey";
import { highestMintableScope } from "../setup/mintableScopes";

/** What the agent field starts as. */
export const FIRST_TOKEN_DEFAULT_AGENT = "claude";

export function useMintFirstToken() {
  const { principal } = useAuth();
  const queryClient = useQueryClient();
  const scope = principal ? highestMintableScope(principal.role, principal.scope) : null;

  const [agent, setAgent] = useState(FIRST_TOKEN_DEFAULT_AGENT);
  const [minted, setMinted] = useState<MintedAccessTokenDoc | null>(null);
  // Its own flag, never read from the mutation's data, which is reset on Done (F4).
  const [made, setMade] = useState(false);

  const mutation = useMutation({
    // The response carries the plaintext. `gcTime: 0` and `reset()` on Done keep the query
    // client from holding it after the dialog closes (F4), as on Setup.
    gcTime: 0,
    mutationFn: (agentName: string) => {
      if (scope === null) {
        throw new Error("This account cannot make access tokens.");
      }
      return mintAccessToken({ name: agentName, scope, agent_label: agentName });
    },
    onSuccess: (doc) => {
      setMinted(doc);
      void queryClient.invalidateQueries({ queryKey: accessTokensQueryKey });
    },
  });

  function make() {
    const agentName = agent.trim();
    if (agentName) {
      mutation.mutate(agentName);
    }
  }

  function dismiss() {
    setMinted(null);
    mutation.reset();
    setMade(true);
  }

  function makeAnother() {
    setMade(false);
  }

  return {
    agent,
    setAgent,
    canMint: scope !== null,
    pending: mutation.isPending,
    error: mutation.error,
    minted,
    made,
    make,
    dismiss,
    makeAnother,
  };
}
