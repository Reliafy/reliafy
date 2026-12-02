import { Link } from "react-router-dom";
import PageHeader from "../components/ui/PageHeader.jsx";
import ApiDocs from "../components/ApiReference.jsx";
import { useAppConfig } from "../ConfigProvider.jsx";
import { apiDocsPage, apiDocsPath } from "../apiDocsPages.js";

// The API docs inside the app (self-hosted, single-user builds; cloud builds
// show the public pages): one route per page (apiDocsPages.js). Token
// management lives in Settings (/settings?tab=api).
export default function ApiDocsPage({ page = "" }) {
  const { mcp: mcpOn } = useAppConfig();
  const meta = apiDocsPage(page);
  const toSettings = <Link to="/settings?tab=api">Settings › API access</Link>;
  const header = (
    <PageHeader
      crumbs={[{ label: "API access", to: "/settings?tab=api" }, page && { label: "Reference", to: apiDocsPath("") }]}
      title={meta.heading}
    >
      {page === "" && (
        <p>
          Everything Reliafy’s Claude connector can do — fit, analyse RBDs, plan
          tests, run strategy calculators, save and share — over plain HTTPS, from
          the <b>reliafy</b> command line or the <b>reliafy-client</b> Python
          package, plus pushing data and sending files. Create a token under{" "}
          {toSettings}.{" "}
          {mcpOn ? (
            <>
              To connect Claude (claude.ai, the desktop and mobile apps, or Claude
              Code) to your account — no token needed, you just sign in — see{" "}
            </>
          ) : (
            <>Claude can also connect over MCP, available on request — see </>
          )}
          <Link to={apiDocsPath("mcp")}>Use Reliafy from Claude (MCP)</Link>.
        </p>
      )}
    </PageHeader>
  );
  return (
    <div className="app">
      <ApiDocs
        page={page}
        header={header}
        tokenNote={<>create one under {toSettings}.</>}
      />
    </div>
  );
}
