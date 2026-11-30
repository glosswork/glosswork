/**
 * Which scopes a signed-in person may mint for themselves, shared by the two screens that mint:
 * Setup's form (`AccessTokensPanel`) and first run's one-click token (`useMintFirstToken`,
 * change 57). One rule in one place, so the two cannot offer different ceilings.
 *
 * This is a courtesy. The server enforces both ceilings regardless
 * (`AccessTokenService._check_ceilings`), independently of what any screen offers.
 */
import { roleScope, type PrincipalRole, type Scope } from "../api/principals";

const SCOPE_ORDER: Record<Scope, number> = { read: 0, write: 1, admin: 2 };
const ALL_SCOPES: Scope[] = ["read", "write", "admin"];

/**
 * The scopes this caller may mint for themselves: capped by role and by their own credential's
 * scope (nobody mints above what they hold), the two ceilings `_check_ceilings` enforces.
 *
 * The role half reads `roleScope` rather than branching on a role string. It used to be
 * `role === "admin" ? "admin" : "write"`, which was correct for two roles and wrong for three:
 * `role_scope` maps `creator -> admin`, so a creator may mint an `admin` PAT, and needs one to
 * reach the schema routes at all. Branching on the string meant the one role that arrived with
 * per-object-type access could not obtain from this panel the one credential it exists to use.
 */
export function mintableScopes(role: PrincipalRole, callerScope: Scope): Scope[] {
  const roleCeiling = roleScope(role);
  const ceiling = SCOPE_ORDER[roleCeiling] <= SCOPE_ORDER[callerScope] ? roleCeiling : callerScope;
  return ALL_SCOPES.filter((scope) => SCOPE_ORDER[scope] <= SCOPE_ORDER[ceiling]);
}

/** The highest scope in `mintableScopes`, or `null` when the caller may mint none. */
export function highestMintableScope(role: PrincipalRole, callerScope: Scope): Scope | null {
  const offered = mintableScopes(role, callerScope);
  return offered.length > 0 ? offered[offered.length - 1] : null;
}
