import { lazy, Suspense, useEffect } from "react";
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigationType,
} from "react-router-dom";
import BuildUpdateWatcher from "./components/BuildUpdateWatcher.jsx";
import Login from "./views/Login.jsx";
import LocalLogin from "./views/LocalLogin.jsx";
import SetPassword from "./views/SetPassword.jsx";
import Landing from "./views/Landing.jsx";
import Blog from "./views/Blog.jsx";
import BlogPost from "./views/BlogPost.jsx";
import WhatsNew from "./views/WhatsNew.jsx";
import WhatsNewPost from "./views/WhatsNewPost.jsx";
import Unsubscribe from "./views/Unsubscribe.jsx";
import TermsPage from "./views/TermsPage.jsx";
import PrivacyPage from "./views/PrivacyPage.jsx";
import LearnArticle from "./views/LearnArticle.jsx";
import GuidesIndex from "./views/GuidesIndex.jsx";
import GuidePage from "./views/GuidePage.jsx";
import ReferenceIndex from "./views/ReferenceIndex.jsx";
import ReferenceFamily from "./views/ReferenceFamily.jsx";
import ApiDocsPublicPage from "./views/ApiDocsPublicPage.jsx";
import ProductPage from "./views/ProductPage.jsx";
import { PRODUCT_PAGES } from "./productPages.jsx";
import { AuthProvider, useAuth } from "./AuthProvider.jsx";
import { ConfigProvider } from "./ConfigProvider.jsx";
import { ConfirmProvider } from "./components/ConfirmProvider.jsx";
import { TaskChangeProvider } from "./components/TaskChange.jsx";
import { WorkspaceProvider } from "./WorkspaceProvider.jsx";
import { LOCAL_AUTH, SELF_HOSTED } from "./firebase.js";
import { installTelemetry, trackEvent } from "./telemetry.js";
import { signInPath } from "./labels.js";
import { publicLibraryId, showsPublicLibrary } from "./libraries.js";
import Loading from "./components/ui/Loading.jsx";

// The authenticated app (and its heavyweight dependencies — Plotly, the RBD
// canvas) is a separate chunk: marketing/blog/learn visitors never download
// it, and it only loads when someone signed-in actually enters the app.
// The public pages above stay statically imported because they hydrate
// prerendered HTML — lazy-loading them would flash a fallback on first paint.
const AppShell = lazy(() => import("./AppShell.jsx"));

// Public read-only artifact viewer (/p/:token). Lazy for the same reason:
// it pulls in the charting components, which marketing pages don't need.
const PublicArtifact = lazy(() => import("./views/PublicArtifact.jsx"));
const OAuthConsent = lazy(() => import("./views/OAuthConsent.jsx"));
// A library's page as anyone sees it (/libraries/:id signed out, or ?as=public).
const PublicLibraryPage = lazy(() => import("./views/PublicLibraryPage.jsx"));

// Gate the app shell behind authentication: while auth initialises show a
// spinner; if signed out, redirect to /login.
function RequireAuth({ children }) {
  const { user, loading } = useAuth();
  const { pathname } = useLocation();
  if (loading) return <div className="auth-loading"><Loading inline /></div>;
  // Somebody who scanned a printed label comes back to it once they've signed in (labels.js).
  if (!user) return <Navigate to={signInPath(pathname)} replace />;
  // Local accounts: a temporary password is changed before anything else.
  if (user.mustChangePassword) return <Navigate to={signInPath(pathname)} replace />;
  return children;
}

// The app behind sign-in, except a library's own address (/libraries/:id), which anyone may
// open: signed out (or with ?as=public, the owner's "Preview as public") it is the standalone
// public page, like a share page; signed in, the app's own page. Every other address still
// needs sign-in.
function AppOrPublicLibrary() {
  const { user, loading } = useAuth();
  const { pathname, search } = useLocation();
  const id = publicLibraryId(pathname);
  if (id && !loading && showsPublicLibrary(pathname, search, !!user)) {
    return (
      <Suspense fallback={<div className="auth-loading"><Loading inline /></div>}>
        <PublicLibraryPage id={id} preview={!!user} />
      </Suspense>
    );
  }
  return (
    <RequireAuth>
      <WorkspaceProvider>
        <Suspense fallback={<div className="auth-loading"><Loading inline /></div>}>
          <AppShell />
        </Suspense>
      </WorkspaceProvider>
    </RequireAuth>
  );
}

// A new page opens at the top (#309): the router keeps the window's scroll
// across a link, so a page could open part-way down with its title under the
// bar. Back and forward (POP) leave the browser's own restoration alone, and
// an in-page #anchor keeps its target.
function ScrollToTop() {
  const { pathname, hash } = useLocation();
  const navType = useNavigationType();
  useEffect(() => {
    if (navType !== "POP" && !hash) window.scrollTo(0, 0);
  }, [pathname]);
  return null;
}

function PageViews() {
  const { pathname } = useLocation();
  useEffect(() => {
    trackEvent("pageview");
  }, [pathname]);
  return null;
}

export default function App() {
  useEffect(() => installTelemetry(), []);
  // No transitions: a click on a page whose code hasn't loaded yet shows
  // "Loading…" straight away. With them, the page you left stayed on screen
  // under the new address until the code arrived, with no sign that anything
  // was happening (seconds on a slow connection).
  return (
    <BrowserRouter useTransitions={false}>
      <PageViews />
      <ScrollToTop />
      <BuildUpdateWatcher />
      <ConfigProvider>
        <AuthProvider>
          <ConfirmProvider>
          <TaskChangeProvider>
          <Routes>
            {/* Marketing storefront (landing, blog) and login only exist on
                multi-user (cloud) builds. Single-user self-host builds go
                straight into the app: these routes fall through to the shell,
                whose catch-all redirects to /home. */}
            {!SELF_HOSTED && <Route path="/" element={<Landing />} />}
            {!SELF_HOSTED && <Route path="/blog" element={<Blog />} />}
            {!SELF_HOSTED && <Route path="/blog/:slug" element={<BlogPost />} />}
            {!SELF_HOSTED && <Route path="/whats-new" element={<WhatsNew />} />}
            {!SELF_HOSTED && <Route path="/whats-new/:slug" element={<WhatsNewPost />} />}
            {/* The Learn index is consolidated into /blog; articles keep their
                own /learn/:slug URLs (those are the indexed pages). */}
            {!SELF_HOSTED && <Route path="/learn" element={<Navigate to="/blog" replace />} />}
            {!SELF_HOSTED && <Route path="/learn/:slug" element={<LearnArticle />} />}
            {!SELF_HOSTED && <Route path="/reference" element={<ReferenceIndex />} />}
            {!SELF_HOSTED && <Route path="/reference/:family" element={<ReferenceFamily />} />}
            {!SELF_HOSTED && <Route path="/api-docs" element={<ApiDocsPublicPage page="" />} />}
            {!SELF_HOSTED && <Route path="/api-docs/authentication" element={<ApiDocsPublicPage page="authentication" />} />}
            {!SELF_HOSTED && <Route path="/api-docs/tools" element={<ApiDocsPublicPage page="tools" />} />}
            {!SELF_HOSTED && <Route path="/api-docs/examples" element={<ApiDocsPublicPage page="examples" />} />}
            {!SELF_HOSTED && <Route path="/api-docs/cli" element={<ApiDocsPublicPage page="cli" />} />}
            {!SELF_HOSTED && <Route path="/api-docs/python" element={<ApiDocsPublicPage page="python" />} />}
            {!SELF_HOSTED && <Route path="/api-docs/files" element={<ApiDocsPublicPage page="files" />} />}
            {!SELF_HOSTED && <Route path="/api-docs/mcp" element={<ApiDocsPublicPage page="mcp" />} />}
            {!SELF_HOSTED && <Route path="/api-docs/v1-routes" element={<ApiDocsPublicPage page="v1-routes" />} />}
            {!SELF_HOSTED &&
              PRODUCT_PAGES.map((p) => (
                <Route key={p.path} path={p.path} element={<ProductPage page={p} />} />
              ))}
            {!SELF_HOSTED && <Route path="/terms" element={<TermsPage />} />}
            {!SELF_HOSTED && <Route path="/privacy" element={<PrivacyPage />} />}
            {/* Signed-token unsubscribe from product-update emails: public,
                client-rendered only (not prerendered, not in the sitemap). */}
            {!SELF_HOSTED && <Route path="/unsubscribe" element={<Unsubscribe />} />}
            {!SELF_HOSTED && <Route path="/login" element={<Login />} />}
            {/* Local accounts: their own sign-in, and choosing a password from a one-time link. */}
            {LOCAL_AUTH && <Route path="/login" element={<LocalLogin />} />}
            {LOCAL_AUTH && <Route path="/set-password" element={<SetPassword />} />}
            {/* In both modes: the how-to guides and share pages (/p/:token).
                With sign-in off (tst, the self-hosted single-user app) a
                share link must still open the shared page, never the
                workspace behind it, and "Read the guide" must open it. */}
            <Route path="/guides" element={<GuidesIndex />} />
            <Route path="/guides/:slug" element={<GuidePage />} />
            <Route
              path="/p/:token"
              element={
                <Suspense fallback={<div className="auth-loading"><Loading inline /></div>}>
                  <PublicArtifact />
                </Suspense>
              }
            />
            {/* OAuth consent for Claude connectors / MCP clients. Public so a
                signed-out user can sign in and come straight back; noindex,
                not prerendered, not in the sitemap. Lazy: rarely visited. */}
            <Route
              path="/oauth/consent"
              element={
                <Suspense fallback={<div className="auth-loading"><Loading inline /></div>}>
                  <OAuthConsent />
                </Suspense>
              }
            />
            <Route path="/*" element={<AppOrPublicLibrary />} />
          </Routes>
          </TaskChangeProvider>
          </ConfirmProvider>
        </AuthProvider>
      </ConfigProvider>
    </BrowserRouter>
  );
}
