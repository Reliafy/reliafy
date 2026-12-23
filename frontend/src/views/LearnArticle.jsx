import { Link, useParams } from "react-router-dom";
import PublicNav from "../components/PublicNav.jsx";
import PublicFooter from "../components/PublicFooter.jsx";
import { useAuth } from "../AuthProvider.jsx";
import { getArticle, renderMarkdown } from "../learn.js";
import { startPath } from "../signIn.js";

// One learn article. Ends with a contextual CTA (from frontmatter) — no popups, no gates: the tool the article is
// about where it names one (``cta_start``), with a link to the product page it supports beside it, else that page.
export default function LearnArticle() {
  const { user } = useAuth();
  const { slug } = useParams();
  const article = getArticle(slug);

  if (!article) {
    return (
      <div className="landing">
        <PublicNav />
        <section className="blog-article">
          <h1>Article not found</h1>
          <p>This guide doesn't exist or may have been moved.</p>
          <Link className="cta cta-ghost" to="/blog">← All articles</Link>
        </section>
        <PublicFooter />
      </div>
    );
  }

  return (
    <div className="landing">
      <PublicNav />

      <article className="blog-article">
        <Link className="blog-back" to="/blog">← Articles</Link>
        <header className="blog-article-head">
          <div className="cluster flex-nowrap text-muted sm">
            <span>{article.readingMinutes} min read</span>
          </div>
          <h1>{article.title}</h1>
        </header>

        <div
          className="blog-prose"
          dangerouslySetInnerHTML={{ __html: renderMarkdown(article.body) }}
        />

        {article.cta && (
          <aside className="learn-cta">
            <p>
              {article.cta.text}
              {article.cta.start && <>{" "}<Link to={article.cta.href}>What it does</Link></>}
            </p>
            <Link className="cta cta-solid" to={article.cta.start ? startPath(user, article.cta.start) : article.cta.href}>{article.cta.label}</Link>
          </aside>
        )}

        <footer className="blog-article-foot">
          <Link className="cta cta-ghost" to="/blog">← All articles</Link>
        </footer>
      </article>

      <PublicFooter />
    </div>
  );
}
