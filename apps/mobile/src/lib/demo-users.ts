export interface DemoUser {
  id: string;
  name: string;
  roleLabel: string;
}

export const DEMO_USERS: DemoUser[] = [
  {
    id: "00000000-0000-0000-0000-000000000001",
    name: "Asha",
    roleLabel: "Client",
  },
  {
    id: "00000000-0000-0000-0000-000000000002",
    name: "Kenji",
    roleLabel: "Freelancer",
  },
  {
    id: "00000000-0000-0000-0000-000000000003",
    name: "Admin",
    roleLabel: "Admin",
  },
];

/**
 * Strip a redundant trailing role suffix (e.g. "Asha Client" -> "Asha")
 * and format wide or narrow labels consistently across login and header bar.
 */
export function shortDemoName(displayName: string, roleLabel: string): string {
  const suffix = ` ${roleLabel}`;
  if (
    roleLabel &&
    displayName.length > suffix.length &&
    displayName.toLowerCase().endsWith(suffix.toLowerCase())
  ) {
    return displayName.slice(0, -suffix.length);
  }
  return displayName;
}

export function formatDemoUserLabel(
  displayName: string,
  roleLabel: string,
  isNarrow = false
): string {
  const short = shortDemoName(displayName, roleLabel);
  if (isNarrow) {
    return short.replace(/^Candidate\b/, "Cand.");
  }
  if (short === "Admin" || short === roleLabel) {
    return short;
  }
  return `${short} · ${roleLabel}`;
}
