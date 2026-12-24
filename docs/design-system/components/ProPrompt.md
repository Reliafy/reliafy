# ProPrompt, ProLink and ProTag

The one way to tell someone without Pro what Pro adds in the place they are, and where to see it (`ProPrompt`); the bare link for the few places a box would be too much (`ProLink`); and the small "Pro" mark beside a Pro-only action before it's clicked (`ProTag`). Needing Pro isn't a fault, so none of them is ever the warning colour.

`frontend/src/components/proPromptGuard.test.js` fails when app code writes "Upgrade to Pro" itself, links or navigates to `/billing` outside its short allow-list (the menu, AI credits, the Settings plan card's billing link), uses the marketing `cta` button class outside the public pages, or brings back the old `upgrade-nudge` card.

## Which one

- **A feature, a figure or a save needs Pro** (a simulation, bootstrap bounds, the API, a storage limit reached, a refused save past the limit): `ProPrompt`.
- **Something free gives the figure now** (a quick simulation, with runs left today): not a Pro offer. An info `Callout` titled with the next step, the free run as its primary button, and Pro as a muted line with a `ProLink`. It turns into a `ProPrompt` when none is left (`AvailabilityUpgrade`).
- **A muted note under a result** that mentions Pro in passing ("A quick estimate · 3 of 5 free runs left today. Pro runs the full simulation for a tighter estimate"), a quiet help line, a dialog's footer, the plan card in Settings: `ProLink`.
- **A Pro-only button or menu item**, before it's clicked: `ProTag` after its label. The server's refusal then shows a `ProPrompt`.

## ProPrompt

`children` (the sentence, inline content: it's wrapped in one `<p>`), `title` (optional, one bold line said first), `actions` (other buttons that belong to it, such as "Download and run it yourself"; they sit before the Pro button), `mark` (false leaves the Pro mark out, for a note about something that still works on the Free plan), `link` (false hides the Pro button, e.g. when the deployment has no billing), `onNavigate` (runs when the Pro button is followed, e.g. to close a dialog), `role` (default `"status"`; `"alert"` for a refused save; `null` for a note that's on the page when it opens), `className` (layout only), and any other attribute (a `ref`, `id`, `data-*`).

- **Look:** an info `Callout` (`bg-subtle` box, `border`, the round "i"), then the Pro mark (`ProTag`'s violet pill, `cat-violet` on `cat-violet-bg`) at the start of the first line, the words at 13/20, and one **secondary** button, "See what Pro adds", under them. On a phone the button is `control-lg` (40px) tall.
- **Words:** one sentence on what Pro adds here, in the site's own words ("Bootstrap bounds are part of Pro. They refit the model 200 times… Wald and likelihood-ratio bounds are free."). Say what stays free when something does. Never "Upgrade to Pro" as a link in the sentence: the button is the link. A server's refusal (`code: "cap"`) is shown as it is.
- **Where it goes:** where the refused action or the missing figure would be, not in a modal. Placement as `Callout` (`space-3` above and below).
- **Showing it:** each caller keeps its own condition (the server's 402 `pro_required`, `storageCapReached`, `isCapRefusal`). `ProPrompt` doesn't check the plan; it's never shown to Pro users because the server never refuses them.
- **A limit is said before the work, and again where it's refused.** At the Free plan's storage limit a list page shows `StorageCapNotice`; every place something new is started (New model, New diagram, New fault tree, a new forecast's or study's dialog) shows `NewCapNotice`: a new one can't be saved, what still works without saving, and both ways out (Pro, or delete one). Neither shows in a team's workspace, which has no limits. On an asset tree's own pages, where the box would outweigh every position's facts, the limit is one muted line (`TreeFullLine`) with a `ProLink`, in place of the add rows; the box stays in the forms.
- **At the limit, the save is greyed, with the reason beside it.** Any form or page that saves something new reads `usePlaces(kind)` (`StorageCap.jsx`): `hit` greys the button, with `capReason(kind, hit)` as its `reason` (a `Button`) or `missing` (a `FormModal`); `last` goes in `LastPlaceNote`, said before the save that takes the last place: first in the dialog, where the limit's own notice goes, or just above a page's Save. Never a line of its own, and with no Pro mark: it's about a save that works. A dialog that adds to the asset tree uses `useTreeFull()`. It's read again when someone comes back to the tab, so the save is live once there's room. A new form is added to the list in `components/storageCap.test.js`. In a team the user can only view, `hit` is `{viewOnly}` with why, so the same save is greyed there too and `capReason` gives that reason; there is no `cap` or `used` on it.
- **A dialog that could only be refused doesn't show its form.** At the limit, New dataset, Save RBD, New fleet forecast and New RCM study open as `CapDialog` (`StorageCap.jsx`): the same title, the notice, where to delete one (a link when that isn't the page behind) and what still works (a download, "Keep working"). Closing it is a secondary button: it isn't the way on. The form is back once there's room.
- **"Shared samples don't count"** is said only on a list that has samples (`StorageCapNotice`'s `rows`).
- **It opens beside work that isn't saved.** With a form half filled in, "See what Pro adds" opens the plans in a new tab and nothing is asked (`data-new-tab`, handled in `useLeaveGuard.js`); with nothing to lose it's an ordinary link.
- **Refused saves:** `FormModal`, `ImportPane`, `EditFitPane` and `ErrorNotice` / `CapRefusal` show a save refused at the Free plan's storage limit as `<ProPrompt role="alert">` in their one error place, with the ref that scrolls it into view.

## ProLink

`look` (`"text"`, the default, an inline link; `"secondary"` or `"primary"`, the link drawn as that button), `onClick` (runs as well as the navigation), `children` (the words; default "See what Pro adds"). Always goes to `/billing` (`PRO_HREF`). `PRO_LINK_LABEL` is the default words, for a `FormModal` submit that sends someone there (New team without Pro).

## ProTag

`always` (show it even before the plan has loaded, when the caller already knows the user isn't entitled). Shown only to users with billing on who aren't Pro or operators (`showProTags` in `plan.js`). `ProMark` (in `ProPrompt.jsx`) is the pill itself; `ProTag` and `ProPrompt` both draw it.

## Replaces

Five forms of the same prompt (December 2026): the warning-coloured `card upgrade-nudge` (11 files; its CSS is gone); `card note` with the public `cta cta-solid` button (9 in-app files; `cta` is now only on public pages); a plain "Upgrade to Pro" link at the end of a sentence; an `evidence-link` inside a warning Callout (fleet alerts); a primary `Button` in the Settings plan card; the Reliability Agent's own `agent-upgrade` card and "Get Pro or credits →" button; `rbd-upgrade` and `mission-pro`.

Source: `frontend/src/components/ui/ProPrompt.jsx`, `ProPrompt.css`; `frontend/src/components/ProTag.jsx`.
