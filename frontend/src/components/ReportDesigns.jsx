import Card, { CardHeader } from "./ui/Card.jsx";
import DesignsSideBySide from "./DesignsSideBySide.jsx";

// The diagrams of one report side by side, before their sections: they were pages apart, so a reader
// compared them from memory. `designs`: reportDesigns(sections); `idOf(index)`: the id of a section's
// heading, which a name links to.
export default function ReportDesigns({ designs, idOf }) {
  return (
    <Card className="report-designs mb-8">
      <CardHeader title="Block diagrams side by side" />
      <DesignsSideBySide designs={designs} href={(d) => `#${idOf(d.index)}`} />
    </Card>
  );
}
