import { FlaskConical } from "lucide-react";

/** "Simulated" badge: flask icon + label, ink-2 on sand at 25% (PRD 10.4). `onDark` keeps AA contrast on asphalt panels. */
export function SimBadge({ label = "Simulated", title, onDark = false }: { label?: string; title?: string; onDark?: boolean }) {
  return (
    <span
      className={`chip ${onDark ? "" : "text-ink-2"}`}
      style={onDark ? { background: "rgba(255,255,255,.14)", color: "#EDE9E1" } : { background: "rgba(201,180,138,.25)" }}
      title={title || "This value comes from the seeded history simulator, not from real dealer data."}
    >
      <FlaskConical size={12} aria-hidden />
      {label}
    </span>
  );
}
