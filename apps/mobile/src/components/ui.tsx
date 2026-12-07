import React from "react";
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  Text,
  View,
} from "react-native";
import { Icon, type IconName } from "./icon";

export function Screen({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <ScrollView
      className="flex-1 bg-slate-50"
      contentContainerClassName="items-center px-4 pt-4 sm:px-6 sm:pt-6"
    >
      <View className={`w-full max-w-[960px] pb-12 ${className}`}>
        {children}
      </View>
    </ScrollView>
  );
}

export function Card({
  children,
  className = "",
  onPress,
}: {
  children: React.ReactNode;
  className?: string;
  onPress?: () => void;
}) {
  if (onPress) {
    return (
      <Pressable
        onPress={onPress}
        className={`bg-white rounded-2xl p-4 sm:p-5 border border-slate-200/80 shadow-sm active:bg-slate-50 ${className}`}
      >
        {children}
      </Pressable>
    );
  }

  return (
    <View
      className={`bg-white rounded-2xl p-4 sm:p-5 border border-slate-200/80 shadow-sm ${className}`}
    >
      {children}
    </View>
  );
}

export function H1({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <Text className={`text-2xl font-bold text-slate-900 ${className}`}>
      {children}
    </Text>
  );
}

export function H2({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <Text className={`text-lg font-semibold text-slate-900 ${className}`}>
      {children}
    </Text>
  );
}

export function Muted({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <Text className={`text-sm text-slate-500 ${className}`}>{children}</Text>
  );
}

export function Badge({
  status,
  label,
  className = "",
}: {
  status: string;
  label?: string;
  className?: string;
}) {
  const norm = status.toLowerCase();
  let bgBorder = "bg-slate-100 border-slate-200";
  let textColor = "text-slate-700";

  if (
    norm === "locked" ||
    norm === "funded" ||
    norm === "invited" ||
    norm === "matched"
  ) {
    bgBorder = "bg-indigo-50 border-indigo-200";
    textColor = "text-indigo-700";
  } else if (
    norm === "submitted" ||
    norm === "revision" ||
    norm === "cannot_check"
  ) {
    bgBorder = "bg-amber-50 border-amber-200";
    textColor = "text-amber-700";
  } else if (
    norm === "paid" ||
    norm === "completed" ||
    norm === "pass" ||
    norm === "met" ||
    norm === "accepted" ||
    norm === "confirmed"
  ) {
    bgBorder = "bg-emerald-50 border-emerald-200";
    textColor = "text-emerald-700";
  } else if (
    norm === "disputed" ||
    norm === "ghosted" ||
    norm === "fail" ||
    norm === "not_met"
  ) {
    bgBorder = "bg-rose-50 border-rose-200";
    textColor = "text-rose-700";
  } else if (
    norm === "draft" ||
    norm === "refunded" ||
    norm === "cancelled" ||
    norm === "transferred" ||
    norm === "no_verdict" ||
    norm === "declined" ||
    norm === "expired" ||
    norm === "withdrawn" ||
    norm === "closed"
  ) {
    bgBorder = "bg-slate-100 border-slate-200";
    textColor = "text-slate-600";
  }

  const displayText = label ?? status.replace(/_/g, " ");

  return (
    <View
      className={`self-start px-2.5 py-0.5 rounded-full border ${bgBorder} ${className}`}
    >
      <Text className={`text-xs font-medium capitalize ${textColor}`}>
        {displayText}
      </Text>
    </View>
  );
}

export function Button({
  title,
  children,
  variant = "primary",
  size = "md",
  icon,
  loading = false,
  disabled = false,
  onPress,
  className = "",
}: {
  title?: string;
  children?: React.ReactNode;
  variant?: "primary" | "secondary" | "danger";
  size?: "md" | "sm";
  icon?: IconName;
  loading?: boolean;
  disabled?: boolean;
  onPress?: () => void;
  className?: string;
}) {
  const isDisabled = disabled || loading;

  let bgClass = "bg-indigo-600 active:bg-indigo-700";
  let textClass = "text-white";

  if (variant === "secondary") {
    bgClass = "bg-white border border-slate-300 active:bg-slate-100";
    textClass = "text-slate-700";
  } else if (variant === "danger") {
    bgClass = "bg-rose-600 active:bg-rose-700";
    textClass = "text-white";
  }

  if (isDisabled) {
    bgClass = "bg-slate-200";
    textClass = "text-slate-400";
  }

  const sizeClass =
    size === "sm" ? "min-h-[36px] px-3 py-1.5" : "min-h-[44px] px-4 py-2.5";

  const iconColor = isDisabled
    ? "#94a3b8"
    : variant === "secondary"
      ? "#475569"
      : "#ffffff";

  return (
    <Pressable
      onPress={isDisabled ? undefined : onPress}
      disabled={isDisabled}
      accessibilityRole="button"
      accessibilityLabel={title}
      accessibilityState={{ disabled: isDisabled, busy: loading }}
      className={`${sizeClass} rounded-xl flex-row items-center justify-center gap-2 ${bgClass} ${className}`}
    >
      {loading ? (
        <ActivityIndicator
          size="small"
          color={variant === "secondary" ? "#64748b" : "#ffffff"}
        />
      ) : (
        <>
          {icon ? <Icon name={icon} size={18} color={iconColor} /> : null}
          <Text className={`font-semibold text-sm text-center ${textClass}`}>
            {title ?? children}
          </Text>
        </>
      )}
    </Pressable>
  );
}

/** 44x44 round secondary icon-only button for header and toolbar actions. */
export function IconButton({
  icon,
  label,
  onPress,
  loading = false,
  disabled = false,
  className = "",
}: {
  icon: IconName;
  label: string;
  onPress?: () => void;
  loading?: boolean;
  disabled?: boolean;
  className?: string;
}) {
  const isDisabled = disabled || loading;

  return (
    <Pressable
      onPress={isDisabled ? undefined : onPress}
      disabled={isDisabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: isDisabled, busy: loading }}
      className={`w-11 h-11 rounded-full items-center justify-center ${
        isDisabled
          ? "bg-slate-200"
          : "bg-white border border-slate-300 active:bg-slate-100"
      } ${className}`}
    >
      {loading ? (
        <ActivityIndicator size="small" color="#64748b" />
      ) : (
        <Icon
          name={icon}
          size={20}
          color={isDisabled ? "#94a3b8" : "#475569"}
        />
      )}
    </Pressable>
  );
}

/** Centered empty state block with an icon badge, title, and action/copy slot. */
export function EmptyState({
  icon,
  title,
  children,
  className = "",
}: {
  icon: IconName;
  title: string;
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <View className={`items-center justify-center py-4 px-2 gap-3 ${className}`}>
      <View className="w-14 h-14 rounded-full bg-indigo-50 items-center justify-center">
        <Icon name={icon} size={28} color="#4f46e5" />
      </View>
      <Text className="text-base font-semibold text-slate-900 text-center">
        {title}
      </Text>
      {children}
    </View>
  );
}

/** Uppercase section header row with an optional leading icon and trailing node. */
export function SectionTitle({
  title,
  icon,
  right,
  className = "",
}: {
  title: string;
  icon?: IconName;
  right?: React.ReactNode;
  className?: string;
}) {
  return (
    <View className={`flex-row items-center justify-between gap-2 ${className}`}>
      <View className="flex-row items-center gap-1.5 flex-1 min-w-0">
        {icon ? <Icon name={icon} size={14} color="#64748b" /> : null}
        <Text className="text-xs font-semibold uppercase tracking-wide text-slate-500 flex-1 min-w-0">
          {title}
        </Text>
      </View>
      {right ? <View className="shrink-0">{right}</View> : null}
    </View>
  );
}

/** Pressable 2-column grid action tile with optional subtitle and badge count. */
export function ActionTile({
  icon,
  title,
  subtitle,
  count,
  onPress,
  className = "",
}: {
  icon: IconName;
  title: string;
  subtitle?: string;
  count?: number;
  onPress?: () => void;
  className?: string;
}) {
  const showCount = typeof count === "number" && count > 0;

  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={showCount ? `${title}, ${count}` : title}
      className={`bg-white rounded-2xl border border-slate-200/80 shadow-sm p-3 min-h-[72px] justify-between gap-2 active:bg-slate-50 ${className}`}
    >
      <View className="flex-row items-start justify-between gap-2">
        <View className="w-9 h-9 rounded-xl bg-indigo-50 items-center justify-center">
          <Icon name={icon} size={18} color="#4f46e5" />
        </View>
        {showCount ? (
          <View className="bg-rose-600 rounded-full px-2 py-0.5 min-w-[20px] items-center justify-center">
            <Text
              className="text-xs font-semibold text-white"
              style={{ fontVariant: ["tabular-nums"] }}
            >
              {count}
            </Text>
          </View>
        ) : null}
      </View>
      <View className="gap-0.5 min-w-0">
        <Text className="text-sm font-semibold text-slate-900">{title}</Text>
        {subtitle ? (
          <Text className="text-xs text-slate-500">{subtitle}</Text>
        ) : null}
      </View>
    </Pressable>
  );
}

export type StatTone = "slate" | "indigo" | "emerald" | "amber" | "rose";

const STAT_TONES: Record<StatTone, { circle: string; iconColor: string }> = {
  slate: { circle: "bg-slate-100", iconColor: "#475569" },
  indigo: { circle: "bg-indigo-50", iconColor: "#4f46e5" },
  emerald: { circle: "bg-emerald-50", iconColor: "#059669" },
  amber: { circle: "bg-amber-50", iconColor: "#d97706" },
  rose: { circle: "bg-rose-50", iconColor: "#e11d48" },
};

/** Compact summary stat card with a label, tabular value, and toned icon circle. */
export function StatTile({
  label,
  value,
  icon,
  tone = "slate",
  className = "",
}: {
  label: string;
  value: string | number;
  icon?: IconName;
  tone?: StatTone;
  className?: string;
}) {
  const toneStyle = STAT_TONES[tone];

  return (
    <View
      className={`bg-white rounded-2xl border border-slate-200/80 shadow-sm p-3.5 gap-2 min-w-0 ${className}`}
    >
      <View className="flex-row items-center justify-between gap-2">
        <Text className="text-xs text-slate-500 flex-1 min-w-0">{label}</Text>
        {icon ? (
          <View
            className={`w-8 h-8 rounded-full items-center justify-center shrink-0 ${toneStyle.circle}`}
          >
            <Icon name={icon} size={16} color={toneStyle.iconColor} />
          </View>
        ) : null}
      </View>
      <Text
        className="text-lg font-bold text-slate-900"
        style={{ fontVariant: ["tabular-nums"] }}
      >
        {value}
      </Text>
    </View>
  );
}

export function ErrorBox({
  message,
  children,
  className = "",
}: {
  message: string;
  children?: React.ReactNode;
  className?: string;
}) {
  if (!message) return null;

  return (
    <View
      className={`bg-rose-50 border border-rose-200 rounded-xl p-4 ${
        children ? "gap-3 " : ""
      }${className}`}
    >
      <Text className="text-sm font-medium text-rose-800">{message}</Text>
      {children}
    </View>
  );
}

export function Loading({
  message = "Loading...",
  className = "",
}: {
  message?: string;
  className?: string;
}) {
  return (
    <View className={`py-12 items-center justify-center gap-3 ${className}`}>
      <ActivityIndicator size="large" color="#4f46e5" />
      <Text className="text-sm text-slate-500">{message}</Text>
    </View>
  );
}
