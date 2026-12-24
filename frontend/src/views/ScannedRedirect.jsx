import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { getScanned } from "../api.js";
import LoadFailed from "../components/LoadFailed.jsx";
import Loading from "../components/ui/Loading.jsx";
import { scannedPage } from "../labels.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";

// What a printed label's code opens (/a/:id): the page of whatever it's on, in whichever of the person's workspaces has
// it. Signed out, they've signed in and come back first (App.jsx). One they can't open is told only that.
export default function ScannedRedirect() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { workspace, setWorkspaceId } = useWorkspace();
  const [error, setError] = useState(null);
  useEffect(() => {
    let live = true;
    getScanned(id).then((found) => {
      if (!live) return;
      if (found.workspace !== workspace) setWorkspaceId(found.workspace);
      navigate(scannedPage(found), { replace: true });
    }, (e) => live && setError(e));
    return () => { live = false; };
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!error) return <div className="app"><Loading card /></div>;
  return (
    <div className="app">
      <LoadFailed header error={error} to="/asset-register" label="Open your assets"
                  notFound="This label isn't for anything you can open. It may be in a workspace you're not in, or what it was on has been deleted." />
    </div>
  );
}
