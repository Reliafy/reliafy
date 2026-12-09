// `npm run lint:js`. Two kinds of rule, and no general style check:
// - the design system's rules that live in the markup (docs/design-system);
// - names: one nothing declares (no-undef) and one nothing uses (no-unused-vars).
//   A name kept on purpose starts with an underscore. What was known and left when
//   the rule came in is counted in eslint-suppressions.json; fix it and run
//   `npx eslint src --prune-suppressions`. Never add to that file to make a change pass.
import globals from "globals";
import react from "eslint-plugin-react";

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
    plugins: { react },
    // Inline comments are ignored: the code's react-hooks comments name a plugin this
    // config doesn't load, and a raw <select> can't be waved through one at a time.
    linterOptions: { noInlineConfig: true, reportUnusedDisableDirectives: "off" },
    rules: {
      "no-restricted-syntax": ["error", { selector: "JSXOpeningElement[name.name='select']", message: SELECT }],
      // A name nothing declares throws when the line runs; an unused one is dead weight.
      "no-undef": "error",
      // ESLint alone doesn't count <Thing /> as a use of Thing; this rule marks it.
      "react/jsx-uses-vars": "error",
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
