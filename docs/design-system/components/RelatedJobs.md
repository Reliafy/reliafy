# RelatedJobs

The other jobs a work order has to do with, on its page (`components/RelatedJobs.jsx`; the words are in `relatedJobs.js`).

- **Related jobs** is a `Panel.Section`, there only when there's one: "Waits for: #12 Isolate the motor", then a `Chip` with where the other job is up to (Closed, Due, Planned for). **Unlink** (`Button` link, quiet) is beside those somebody linked; a repair raised from a finding stays linked, and is said beside the finding on one job and in the page's "Raised from" line on the other.
- A package's job says which others are done **At the same stop** (packages that join or need its visit), and a line for each visit it covers: "Covers Quarterly service's visit due 15 Nov 2027". Nobody linked those, so they have no Unlink.
- **Link another job…** and **Copy…** are in the page's ⋯, each a `FormModal` (`LinkJob`, `CopyJob`).
- **How** is asked as a sentence from this job's side: This one waits for it, It waits for this one, Both have the same cause, This one repairs what it found, It repairs what this one found.
- A job that waits says **Waits for #12** on its row in Orders and My work, while that one isn't done.
- Starting it asks first with `useConfirm` (**Start it anyway**, **Not yet**). It's a warning, never a refusal.

Words: "waits for", never "depends on" or "blocked by". "Repair", "same cause", "copied from".

# Saved views

`OrderViews.jsx`, above the filters on Orders. The filters live in the address, so a view is an address with a name. The drop-down shows once there's a view; **Save this view…** once something is narrowed and no view matches; the chosen one's ⋯ has Rename and Delete. In a team, **Everyone in the workspace has it** is a `Checkbox`, off to start with.

`useAddressWords` keeps a search box's words in the address: what's typed shows at once, and the address follows when the typing stops.
