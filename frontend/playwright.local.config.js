import base from "./playwright.config.js";
export default { ...base, projects: base.projects.map((p) => ({ ...p, use: { ...p.use, launchOptions: { executablePath: "/opt/pw-browsers/chromium" } } })) };
