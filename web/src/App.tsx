/**
 * App shell: a sidebar (docs/DESIGN.md 8.1 and 9).
 *
 * At or above 960px `Sidebar` renders a 224px column on `ground`; below it `ShellTopBar` renders
 * a top bar whose `Menu` reaches the same destinations. Exactly one of the two is in the DOM at
 * a time -- see `hooks/useIsWideViewport.ts` for why that matters more than it looks.
 *
 * `/login` is the one route reachable signed-out (`RequireAuth` redirects everything else there);
 * everything under it renders the signed-in principal through the attribution primitive
 * (`ui/Avatar.tsx`, DD-26) plus a sign-out control from `GET /api/v1/me`.
 *
 * **There is no search box in the header.** Search is a sidebar destination and the `/` key,
 * both reaching `/search`, which owns `q`/`mode`/`types`/`filter` from there on per
 * `search/searchParams.ts`. Only the entry point moved.
 */
import { Route, Routes } from "react-router-dom";

import { ActivityPage } from "./activity/ActivityPage";
import { CsvImportWizardPage } from "./csv-import/CsvImportWizardPage";
import { InboxPage } from "./inbox/InboxPage";
import { IndexRoute } from "./routes/IndexRoute";
import { ObjectTypePage } from "./routes/ObjectTypePage";
import { RecordRoute } from "./routes/RecordRoute";
import { SchemaEditorIndexRoute } from "./schema-editor/SchemaEditorIndexRoute";
import { SchemaEditorPage } from "./schema-editor/SchemaEditorPage";
import { SearchPage } from "./search/SearchPage";
import { PeoplePage } from "./people/PeoplePage";
import { SetupPage } from "./setup/SetupPage";
import { LoginPage } from "./auth/LoginPage";
import { ConnectPage } from "./connect/ConnectPage";
import { RequireAuth } from "./auth/RequireAuth";
import { useAuth } from "./auth/useAuth";
import { Sidebar } from "./app/Sidebar";
import { ShellTopBar } from "./app/ShellTopBar";
import { TrialBanner } from "./app/TrialBanner";
import { useSearchHotkey } from "./app/useSearchHotkey";
import { cx } from "./ui/cx";
import { useIsWideViewport } from "./hooks/useIsWideViewport";
import { useObjectTypes } from "./hooks/useObjectTypes";
import { usePendingProposalCount } from "./hooks/usePendingProposalCount";
import { useWorkspace } from "./hooks/useWorkspace";

/**
 * `AuthProvider` wraps this from the outside (`main.tsx` for the real app,
 * `test/renderWithProviders.tsx` for tests) rather than being owned here, so every test renders
 * under exactly one provider whether it mounts `<App />` whole or a routed page in isolation.
 */
export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      {/* The consent screen Claude or ChatGPT sends a person to (change 61). Signed in, but
          outside the shell: the person arrived from another app and goes back to it. The
          server answers this path with the SPA whether or not GW_OAUTH_ENABLED is on; off,
          the screen's one read is a 404 and it shows the expired message. */}
      <Route
        path="/workspace/connect/:requestId"
        element={
          <RequireAuth>
            <ConnectPage />
          </RequireAuth>
        }
      />
      <Route
        path="/*"
        element={
          <RequireAuth>
            <Shell />
          </RequireAuth>
        }
      />
    </Routes>
  );
}

function Shell() {
  const { data: objectTypes } = useObjectTypes();
  const { data: workspace } = useWorkspace();
  const { principal, logout } = useAuth();
  // Gated on the credential's own scope, so a member's session never fires the 403 that route
  // would return. `null` means "cannot read", which is not zero.
  const pendingCount = usePendingProposalCount(principal?.scope);
  const isWide = useIsWideViewport();
  useSearchHotkey();

  const shellProps = {
    workspace,
    objectTypes: objectTypes ?? [],
    principal,
    pendingCount,
    onSignOut: () => void logout(),
  };

  return (
    <div className={isWide ? "flex min-h-screen" : "flex min-h-screen flex-col"}>
      {isWide ? <Sidebar {...shellProps} /> : <ShellTopBar {...shellProps} />}
      {/* `min-w-0` is load-bearing beside a flex sibling: without it a wide table's intrinsic
          width pushes `main` past the viewport instead of scrolling inside its own card. */}
      {/* **No `overflow` of its own beside the sidebar, on either axis.** The window is the
          scroller: `main` is as tall as its content inside a `min-h-screen` row, so an
          `overflow-y-auto` here never scrolled anything, and what it did do was make `main` a
          scroll container, which stops anything inside it sticking to the window. The table's
          toolbar sticks (`TableView.tsx`), so `main` must stay `visible`; any other value on
          either axis brings the scroll container back.

          The price is that `main` no longer absorbs sideways overflow: something wider than it
          now scrolls the page, and the sticky sidebar with it. A wide table scrolls inside its
          own wrapper and a popover keeps itself inside the viewport (`ui/Popover.tsx`), and
          `e2e/table-pilot-findings.spec.ts` asserts no shell route scrolls the page sideways.

          Under the top bar, below the `shell` breakpoint, nothing sticks and it is unchanged. */}
      <main className={cx("min-w-0 flex-1 px-6 py-5", !isWide && "overflow-y-auto")}>
        {/* Only for a workspace on trial: a document that has arrived and whose `trial` is an
            object. `null` and no key at all are the same case, and then nothing is rendered
            here, so a self-hosted workspace's markup is what it was. The first child of
            `main`, so it sits at the head of the main column whichever shell is showing. */}
        {workspace?.trial ? <TrialBanner trial={workspace.trial} /> : null}
        <Routes>
          <Route path="/" element={<IndexRoute />} />
          {/* Two routes, not one: below 960px `/inbox` is the list and
              `/inbox/:proposalId` is the detail, which is what makes the Back button return to
              the list rather than leave the Inbox (docs/DESIGN.md 9). It is also the URL the
              API's approval message hands to every agent, so it has to exist as a link a person
              can be sent. Both sit above `/:objectTypeKey`; React Router ranks static segments
              higher, so an object type keyed `inbox` is shadowed here, as one keyed `search` or
              `login` is. Those three are the whole set, plus the server's own paths, which a
              reload reaches before this router does. Nothing in the backend reserves an
              object-type key (DD-20 reserves eight FIELD names, at
              `fieldtypes.validate_field_key`), so this comment is the only record of it. */}
          <Route path="/inbox" element={<InboxPage />} />
          <Route path="/inbox/:proposalId" element={<InboxPage />} />
          {/* **No route at bare `/workspace`, and nothing here a type keyed `workspace` serves**:
              its table, its import page and its record pages all stay below. An address these
              screens used to live at is decided below the type routes, by `routes/oldAddresses.ts`,
              because a static redirect here would take the address from a type with that key. */}
          <Route path="/workspace/schema" element={<SchemaEditorIndexRoute />} />
          <Route path="/workspace/schema/new" element={<SchemaEditorPage />} />
          <Route path="/workspace/schema/:objectTypeKey" element={<SchemaEditorPage />} />
          <Route path="/workspace/activity" element={<ActivityPage />} />
          <Route path="/workspace/people" element={<PeoplePage />} />
          <Route path="/workspace/setup" element={<SetupPage />} />
          <Route path="/search" element={<SearchPage />} />
          <Route path="/:objectTypeKey/import" element={<CsvImportWizardPage />} />
          <Route path="/:objectTypeKey" element={<ObjectTypePage />} />
          <Route path="/:objectTypeKey/:recordKey" element={<RecordRoute />} />
        </Routes>
      </main>
    </div>
  );
}
