import Chip from "../components/ui/Chip.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
// Placeholder view for features that aren't built yet.
export default function ComingSoon({ title, subtitle, description }) {
  return (
    <div className="app">
      <header>
        <div>
          <h1>{title}</h1>
          {subtitle && <p>{subtitle}</p>}
        </div>
      </header>
      <EmptyState level={2} title={`${title} aren’t available yet`} body={description}>
        <Chip tone="accent">Coming soon</Chip>
      </EmptyState>
    </div>
  );
}
