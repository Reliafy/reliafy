// `npm run lint:js`. Two kinds of rule, and no general style check:
// - the design system's rules that live in the markup (docs/design-system);
// - names: one nothing declares (no-undef) and one nothing uses (no-unused-vars);
// - React hooks: called only at the top of a component or hook (rules-of-hooks, an
//   error), and effects listing what they read (exhaustive-deps, a warning: `lint:js`
//   runs --quiet, so `npx eslint src` lists them; fix them as you touch a file).
//   A name kept on purpose starts with an underscore. Nothing is suppressed: there is
//   no eslint-suppressions.json, and none is to be added to make a change pass.
import globals from "globals";
import react from "eslint-plugin-react";
import reactHooks from "eslint-plugin-react-hooks";

const SELECT = "No raw <select>: use the shared Select (components/Select.jsx, or Select from components/ui/Controls.jsx in a form). See docs/design-system/components/Select.md.";

export default [
  {
    files: ["src/**/*.{js,jsx}"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
      parserOptions: { ecmaFeatures: { jsx: true } },
      globals: globals.browser,
    },
    plugins: { react, "react-hooks": reactHooks },
    // Inline comments are ignored: a raw <select> can't be waved through one at a time,
    // nor a hook. (The code's older react-hooks comments do nothing.)
    linterOptions: { noInlineConfig: true, reportUnusedDisableDirectives: "off" },
    rules: {
      "no-restricted-syntax": ["error", { selector: "JSXOpeningElement[name.name='select']", message: SELECT }],
      // A name nothing declares throws when the line runs; an unused one is dead weight.
      "no-undef": "error",
      // ESLint alone doesn't count <Thing /> as a use of Thing; this rule marks it.
      "react/jsx-uses-vars": "error",
      // A hook called conditionally, in a loop or after an early return runs in a different
      // order from one render to the next and reads another hook's state.
      "react-hooks/rules-of-hooks": "error",
      // An effect that reads a value it doesn't list can show a stale answer.
      "react-hooks/exhaustive-deps": "warn",
      "no-unused-vars": ["error", {
        vars: "all",
        args: "after-used",
        argsIgnorePattern: "^_",
        varsIgnorePattern: "^_",
        destructuredArrayIgnorePattern: "^_",
        ignoreRestSiblings: true,
        caughtErrors: "none",
      }],
    },
  },
  {
    // Run by node: the unit tests (node --test) and the prerender's server-side entry.
    files: ["src/**/*.test.js", "src/prerender-entry.jsx", "src/firebase.ssr-stub.js"],
    languageOptions: { globals: { ...globals.browser, ...globals.node } },
  },
  {
    // The shared Select itself draws no <select>; these files only name it in comments.
    files: ["src/components/Select.jsx", "src/components/ui/Controls.jsx"],
    rules: { "no-restricted-syntax": "off" },
  },
];
