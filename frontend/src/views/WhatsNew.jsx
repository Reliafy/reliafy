import { Link } from "react-router-dom";
import PublicNav from "../components/PublicNav.jsx";
import PublicFooter from "../components/PublicFooter.jsx";
import { updates, formatDate } from "../updates.js";
import EmptyState from "../components/ui/EmptyState.jsx";

// Public "What's new" index: product updates, newest first. Same layout as the
// blog list (and the same content as the monthly product-update email).
export default function WhatsNew() {
  return (
    <div className="landing">
      <PublicNav />

      <section className="blog-list">
        <header className="blog-head">
          <div className="landing-eyebrow">What's new</div>
          <h1>Product updates</h1>
          <p className="text-muted lg">
            What's changed in Reliafy, roughly monthly. For explainers of the
            methods themselves, <Link to="/blog">see the blog</Link>.
          </p>
        </header>

        {updates.length === 0 ? (
          <EmptyState inline>Nothing here yet — check back soon.</EmptyState>
        ) : (
          <ul className="blog-posts">
            {updates.map((u) => (
              <li key={u.slug}>
                <Link className="blog-card" to={`/whats-new/${u.slug}`}>
                  <div className="cluster flex-nowrap text-muted sm">
                    <time>{formatDate(u.date)}</time>
                  </div>
                  <h2>{u.title}</h2>
                  <p className="text-muted">{u.summary}</p>
                  <span className="blog-more">Read more →</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <PublicFooter />
    </div>
  );
}
