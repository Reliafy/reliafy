import PublicNav from "../components/PublicNav.jsx";

// Privacy Policy for Reliafy Cloud. Honest and specific: what we collect, the
// exact subprocessors, and how to get data deleted. Self-hosted instances send
// us nothing — and ship with AI_STORE off, so the provider-side conversation
// retention described here applies to Cloud only.
export default function PrivacyPage() {
  return (
    <div className="landing">
      <PublicNav />
      <article className="blog-article">
        <header className="blog-article-head">
          <div className="cluster flex-nowrap text-muted sm"><time>Effective 8 October 2026</time></div>
          <h1>Privacy Policy</h1>
        </header>
        <div className="blog-prose">
          <p>
            This policy covers <strong>Reliafy Cloud</strong>. If you self-host the
            open-source version, your data lives on your own infrastructure and none
            of it reaches us.
          </p>

          <h2>What we collect</h2>
          <ul>
            <li><strong>Account details:</strong> your email address and display name,
              via sign-in with email/password or Google.</li>
            <li><strong>Your content:</strong> the datasets (CSV files), fitted models,
              and reliability block diagrams you save.</li>
            <li><strong>Files you upload to import:</strong> used only to import them. A
              file imported in the app is read during the import and not stored; only
              what you save from it is kept. A file sent through an assistant's upload
              link (which works for 15 minutes) is deleted as soon as it's imported, or
              automatically an hour after it arrived if it isn't.</li>
            <li><strong>Billing records:</strong> your plan, AI credit balance, and a
              ledger of credit grants and usage. Card details go directly to Stripe —
              we never see or store them.</li>
            <li><strong>AI conversations:</strong> when you use the assistant, your
              messages — and the data the assistant reads in order to act for you —
              are sent to our AI provider to generate a response. Those conversations
              are <strong>retained by the provider</strong>, and we can read them back
              to check the assistant is answering correctly and to fix problems. We
              don't keep transcripts in our own database, and we don't use them to
              train models — and our AI providers' terms commit them to the same. Treat it like any hosted tool: don't
              paste anything you wouldn't want retained.</li>
            <li><strong>Connected apps:</strong> if you connect an AI assistant such as
              Claude to your account, you approve it on a Reliafy sign-in screen (OAuth),
              and it can then read your datasets, models and diagrams and create new ones
              on your behalf. We keep a record of which app you connected, when, and when
              it last used that access. What the assistant does with the data it reads is
              governed by its provider's terms, not ours. You can disconnect it at any
              time in Settings → Connected apps.</li>
            <li><strong>Operational logs:</strong> standard request logs (timestamps,
              endpoints, status codes) for reliability and debugging.</li>
            <li><strong>Usage analytics:</strong> records of the pages you visit, the
              site that referred you, and actions you take within the Service (such as
              creating an account or fitting a model). We collect these in our own
              systems solely to understand how the Service is used and to improve it,
              and retain them for no longer than 90 days.</li>
          </ul>
          <p>We don't use advertising or third-party analytics trackers, and usage
            analytics are never shared with or sold to third parties.</p>

          <h2>How we use it</h2>
          <p>
            Only to operate and improve the Service: authenticating you, storing your
            work, processing payments, metering AI usage, checking the assistant is
            working properly, fixing problems, and understanding how the Service is
            used so we can improve it. We never
            sell your data, and we don't use your datasets or AI conversations to
            train machine-learning models.
          </p>

          <h2>Emails we send</h2>
          <p>
            We may send account holders a few short emails: a welcome when you sign
            up, a getting-started tip a few days later, and occasional product
            updates about changes to the Service. Links in them are tagged with the
            email they came from, so we can count what each email brings in through
            the first-party analytics described above. Every one has an
            unsubscribe link, and you can also turn them off in Settings. Emails
            you trigger yourself, like team invites and shares, are separate and
            aren't affected.
          </p>

          <h2>Who processes it (subprocessors)</h2>
          <ul>
            <li><strong>Google Cloud / Firebase</strong> — hosting (Cloud Run) and
              authentication.</li>
            <li><strong>MongoDB Atlas</strong> — the database holding your account and
              content.</li>
            <li><strong>Stripe</strong> — payment processing and subscription
              management.</li>
            <li><strong>OpenAI</strong> — processes assistant conversations to generate
              responses, and retains them so we can review how the assistant is
              performing. Its API terms commit that this data is not used to train
              models.</li>
            <li><strong>Anthropic</strong> — runs the Reliability Agent (a Pro
              feature) and stores those agent sessions so you can revisit them.
              Its commercial terms likewise commit that this data is not used to
              train models.</li>
          </ul>

          <h2>Where it lives and how long</h2>
          <p>
            Application data is stored in MongoDB Atlas and Google Cloud (our primary
            region is Australia). We keep your content for as long as your account
            exists. Deleting an item in the app removes it from the live database;
            deleting your account removes your content and profile.
          </p>
          <p>
            Assistant conversations are the exception: they sit with our AI provider
            under their API retention terms rather than in our database, so deleting
            your account removes your content and profile from our systems but does
            not erase the provider's copy of earlier conversations. Email us if you
            need those dealt with and we'll do what the provider allows.
          </p>

          <h2>Your rights</h2>
          <p>
            You can access and delete your content in the app at any time. To export
            everything, delete your account entirely, or ask what we hold about you,
            email <a href="mailto:hello@reliafy.com">hello@reliafy.com</a> and
            we'll action it promptly. If you're in a jurisdiction with specific data
            rights (GDPR, Australian Privacy Principles), we'll honour them.
          </p>

          <h2>Cookies and local storage</h2>
          <p>
            We use browser storage only for sign-in session tokens (Firebase
            Authentication) and small UI preferences (like whether the assistant
            panel is open). No advertising or cross-site tracking cookies.
          </p>

          <h2>Changes</h2>
          <p>
            If this policy changes materially we'll update this page and note the new
            effective date; for significant changes we'll email account holders.
          </p>

          <h2>Contact</h2>
          <p>
            Privacy questions or requests:{" "}
            <a href="mailto:hello@reliafy.com">hello@reliafy.com</a>.
          </p>
        </div>
      </article>
      <footer className="landing-foot"><span>© Reliafy</span></footer>
    </div>
  );
}
