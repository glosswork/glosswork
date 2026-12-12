/**
 * The consent screen's message and its one side effect, kept out of `ConnectPage.tsx` so that
 * file exports only a component (`react-refresh/only-export-components`).
 */

/** C8. Also the fallback for any failure, since every refusal here means "start again". */
export const EXPIRED_MESSAGE =
  "This connection request has expired. Go back to the app and click Connect again.";

/** Sends the window to the app. A seam so a test can observe it without leaving jsdom. */
export const leaveFor = {
  go(url: string): void {
    window.location.assign(url);
  },
};
