// SSR stand-in for firebase.js used only by the build-time prerender (see
// vite.ssr.config.js). The marketing pages never touch Firebase during a
// server render — effects don't run — so the auth SDK is never loaded.
export const AUTH_DISABLED = false;
export const LOCAL_AUTH = false;
export const SELF_HOSTED = false;

export const LOCAL_PUBLIC_PREFIXES = ["/guides", "/p"];

export function isLocalPublicPath() {
  return true;
}

export function publicUrl(path = "/") {
  return path.startsWith("/") ? path : `/${path}`;
}

export function loadAuth() {
  return Promise.resolve(null);
}
