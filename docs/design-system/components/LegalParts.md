# LegalParts

Work a law, a regulation or a standard requires, on its job: what closing asks, what a closed job says, and adding what was left out (`components/LegalParts.jsx`; the words and what's sent are in `legalWork.js`).

## The mark

A neutral `Chip`, "Required by law" (`LEGAL_MARK`), after the priority: a job's head, a row on Orders and My work, a calendar entry with room for chips. It's a fact about the work, not a warning. A closed job's head adds **Failed** (danger), **Something missing** and **No proof yet** (warning). Home's lists have no chips beside a name, so the words go in the row's line.

## LegalClosing

`<LegalClosing wo={wo} rows={askedOf(wo, ticked)} again={againOf(wo)} form={form} onChange={fn} on={day} onFile={fn} />`

A `Section` in the form that closes a job, after its notes. Only what must be known is asked for: **Who inspected or did it** and **Result** (`ChoiceChips`: Passed, Passed with conditions, Failed). The certificate's number, the day it runs out and the file are marked optional, because a certificate often comes later. What's missing is said on the Close button, as everything else on that form is.

- **Several tasks**: who and the certificate are asked once, first, then each task is one line with its three chips. A law they share is said once. **Different inspector or certificate** opens a line's own fields. Never the whole set of fields for each line.
- A task that failed on the job this one was raised from is a `Checkbox`, "… was inspected again", and asks for nothing until it's ticked.
- A file goes on the job as it's added (`AddDocument`), so closing never waits for an upload.
- Under a failed result, one muted line says what it does.

## LegalSaid

`<LegalSaid wo={wo} viewOnly={false} onChanged={fn} />`

The same for a closed job, near its top: a line a task with its result's `Chip`, **No proof yet**, who, the certificate and the law. One secondary button gives what's still blank (**Add what's missing…** or **Add certificate details…**), in a `FormModal` with only the blank fields. Changing what's already said is **Correct this close…** ([JobRecord](JobRecord.md)), which asks why.

## LegalFields

The fields themselves, shared by the close, the correction and the dialog. `ask` says which are wanted of a row; `required` leaves off "optional" on who and the result.

## AddDocument

`<AddDocument which="pdf" target={{ target_id }} kind="certificate" example={{ url, title }} onAdded={fn} onCancel={fn} />`

The form that adds a PDF or a link, in `MaintenanceParts.jsx`. `DocumentsCard` (an asset's, a class's and a job's documents) uses it too; `kind`, `example` and `empty` are the only things that differ between them.

Words: "required by law", "inspected", "runs out", "No proof yet". Never "compliant", "non-compliant", "statutory" or "expired".
