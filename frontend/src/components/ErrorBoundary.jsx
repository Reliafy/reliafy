import { Component } from "react";
import { reportError } from "../telemetry.js";

import Card from "./ui/Card.jsx";
// Catches render crashes so a bug shows a recoverable card instead of a
// white screen, and reports the error to the backend log. ``fallback``: the
// card a boundary inside a page shows instead of the whole-app one.
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null, ref: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    this.setState({ ref: reportError(error?.message, `${error?.stack || ""}\n${info?.componentStack || ""}`) });
  }

  render() {
    if (!this.state.error) return this.props.children;
    // A local boundary (a panel inside a page) shows its own small card.
    if (this.props.fallback) return this.props.fallback;
    return (
      <div className="app p-8">
        <Card className="error-boundary">
          <h2>Something went wrong</h2>
          <p className="text-muted">
            The page hit an unexpected error. It's been reported — reloading
            usually fixes it, and your saved work is safe on the server.
          </p>
          {this.state.ref && <p className="text-muted">Reference {this.state.ref}</p>}
          <div style={{ display: "flex", gap: "0.6rem" }}>
            <button onClick={() => window.location.reload()}>Reload</button>
            <button
              className="secondary"
              onClick={() => { window.location.href = "/home"; }}
            >
              Go to Home
            </button>
          </div>
        </Card>
      </div>
    );
  }
}
