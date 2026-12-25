import React from "react";
import { SymbolView, type AndroidSymbol, type SFSymbol } from "expo-symbols";
import { colors } from "@/lib/theme";

const ICONS = {
  home: { ios: "house", android: "home" },
  activity: { ios: "bell", android: "notifications" },
  profile: { ios: "person.crop.circle", android: "account_circle" },
  invites: { ios: "envelope", android: "mail" },
  refresh: { ios: "arrow.clockwise", android: "refresh" },
  add: { ios: "plus", android: "add" },
  summary: { ios: "chart.bar", android: "bar_chart" },
  shield: { ios: "shield.lefthalf.filled", android: "shield" },
  inbox: { ios: "tray", android: "inbox" },
  dispute: { ios: "hammer", android: "gavel" },
  lock: { ios: "lock.fill", android: "lock" },
  check: { ios: "checkmark.circle.fill", android: "check_circle" },
  clock: { ios: "clock", android: "schedule" },
  warning: { ios: "exclamationmark.triangle.fill", android: "warning" },
  search: { ios: "magnifyingglass", android: "search" },
  wallet: { ios: "wallet.bifold", android: "account_balance_wallet" },
  money: { ios: "banknote", android: "payments" },
  rescue: { ios: "lifepreserver", android: "support" },
  invite_person: { ios: "person.badge.plus", android: "group_add" },
  chevron: { ios: "chevron.right", android: "chevron_right" },
  logout: { ios: "rectangle.portrait.and.arrow.right", android: "logout" },
  edit: { ios: "pencil", android: "edit" },
  verified: { ios: "checkmark.seal.fill", android: "verified" },
  history: { ios: "clock.arrow.circlepath", android: "history" },
  send: { ios: "paperplane", android: "send" },
  close: { ios: "xmark", android: "close" },
  document: { ios: "doc.text", android: "description" },
  ai: { ios: "sparkles", android: "auto_awesome" },
  people: { ios: "person.2", android: "group" },
  work: { ios: "briefcase", android: "work" },
  menu_account: { ios: "person.crop.circle", android: "account_circle" },
  back: { ios: "chevron.left", android: "chevron_left" },
  link: { ios: "link", android: "link" },
  swap: { ios: "arrow.left.arrow.right", android: "swap_horiz" },
} as const satisfies Record<string, { ios: SFSymbol; android: AndroidSymbol }>;

export type IconName = keyof typeof ICONS;

/** Renders a platform-native symbol (SF Symbols on iOS, Material Symbols on Android/web). */
export function Icon({
  name,
  size = 20,
  color = colors.mutedForeground,
}: {
  name: IconName;
  size?: number;
  color?: string;
}) {
  const entry = ICONS[name];
  return (
    <SymbolView
      name={{ ios: entry.ios, android: entry.android, web: entry.android }}
      size={size}
      tintColor={color}
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    />
  );
}
