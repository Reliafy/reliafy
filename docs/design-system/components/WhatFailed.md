# WhatFailed

What failed, said or put right on a work order that has closed (`components/WhatFailed.jsx`; the words are in `whatFailed.js`).

- **Say what failed**, or **Change** where a failure mode is named, is a quiet `Button` link beside each thing done that a failure mode goes with. A corrective job closed with nothing recorded has one secondary **Say what failed** instead.
- It opens a `FormModal`: what was done and when, then only the questions the record leaves open. **On** when it could be one of several assets, **Did it fail?** for a replacement, then the shared `FailureModePicker`. Save says why it's waiting ("It says that already.").
- `?failed=<the action's id>` on the job's address opens it asking. Performance's list of repairs that named no failure mode links there. The parameter goes when the dialog closes, so a reload doesn't ask again.
- Each change is a muted line under what it's about: "Changed by Ana on 10 Dec 2026, from Seal leaking to Bearing worn."
- Life models fitted to the old answer show in one warning `Callout`, each a link to the asset's Models tab, with the decisions resting on it. Nothing is refitted.

Words: "say what failed", never "edit" or "reopen the job".
