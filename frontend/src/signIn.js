// Where a person is sent to sign in or sign up, and where they go after. A visitor who came for one thing (a block
// diagram, a fit, a link somebody sent) lands on it once they have an account, not on Home.
// Login and LocalLogin read ``next`` and take a path on this site only.

const HOME = "/home";

// The sign-in page for somebody who opened a page of the app signed out: it comes back to that page.
// location: the router's ({ pathname, search, hash })
export function signInPath({ pathname = "", search = "", hash = "" } = {}) {
  if (!pathname || pathname === "/" || pathname === HOME) return "/login";
  return `/login?next=${encodeURIComponent(pathname + search + hash)}`;
}

// A public page's "Get started": straight there for somebody signed in, else the create-account form and then there.
export function startPath(user, to = HOME) {
  if (user) return to;
  return to === HOME ? "/login?signup" : `/login?signup&next=${encodeURIComponent(to)}`;
}
