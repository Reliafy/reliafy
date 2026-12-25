# NoticeBanner

A deployment's notice to everyone, one line above the app frame (under the top bar): for example planned downtime, or an install's subscription ending soon. The notices come from `GET /api/config` (`notices`, added by installed extensions); with none, nothing renders.

- **Levels:** `info` (`bg-subtle`, the "i" glyph), `warning` (`warning-bg` / `warning-border`, "!"), `danger` (`danger-bg` / `danger-border`, "✕"). The glyph and the words carry the meaning; colour only reinforces it.
- **Words:** what's happening and what it means for the person, in one or two sentences ("Reliafy will be down for an upgrade on 14 Jan 2027 from 18:00 to 19:00 (AEST). Save your work before then.").
- Not dismissable: it's about the whole install, and it goes when the condition does.
- For a message about one person's own account (an unverified email), use the verify-email banner instead.
