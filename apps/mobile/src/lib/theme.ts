/**
 * Theme colours as hex, for parts that take a colour prop instead of a class name
 * (icons, spinners, the navigation header and tab bar).
 * They mirror the CSS variables in src/tailwind.css: change both together.
 */
export const colors = {
  foreground: "#0e1525",
  mutedForeground: "#535d6e",
  primary: "#142543",
  primaryForeground: "#ffffff",
  accent: "#e4e9f1",
  background: "#f5f7f9",
  card: "#ffffff",
  border: "#dadfe7",
  destructive: "#b22437",
  success: "#0f6b4e",
  warning: "#a34d0a",
  brass: "#865e1d",
  brassBright: "#dbb976",
  ink: "#101e37",
  inkForeground: "#ffffff",
  inkMuted: "#b2bfd1",
} as const;
