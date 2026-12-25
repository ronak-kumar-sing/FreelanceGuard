import React from "react";
import { ActivityIndicator, Pressable, ScrollView, View } from "react-native";
import { Badge as UIBadge } from "@/components/reusables/badge";
import { Button as UIButton } from "@/components/reusables/button";
import { Card as UICard } from "@/components/reusables/card";
import { Text as UIText, TextClassContext } from "@/components/reusables/text";
import { cn } from "@/lib/utils";
import { Icon, type IconName } from "./icon";
import { colors } from "@/lib/theme";

export { Avatar, AvatarFallback } from "@/components/reusables/avatar";
export { Input } from "@/components/reusables/input";
export { Label } from "@/components/reusables/label";
export { Progress } from "@/components/reusables/progress";
export { Separator } from "@/components/reusables/separator";
export { Skeleton } from "@/components/reusables/skeleton";
export { Switch } from "@/components/reusables/switch";
export { Text as UIText } from "@/components/reusables/text";
export { Textarea } from "@/components/reusables/textarea";

export function Screen({
  children,
  wide = false,
  className,
}: {
  children: React.ReactNode;
  wide?: boolean;
  className?: string;
}) {
  return (
    <ScrollView
      className="flex-1 bg-background"
      contentContainerClassName="items-center px-4 pt-5 sm:px-6 sm:pt-8"
    >
      <View
        className={cn(
          "w-full pb-16",
          wide ? "max-w-[960px]" : "max-w-[720px]",
          className
        )}
      >
        {children}
      </View>
    </ScrollView>
  );
}

export function Card({
  children,
  className,
  onPress,
}: {
  children: React.ReactNode;
  className?: string;
  onPress?: () => void;
}) {
  const surfaceClass = cn(
    "gap-0 py-0 p-4 sm:p-5 rounded-2xl border border-border shadow-none",
    className
  );

  if (onPress) {
    return (
      <TextClassContext.Provider value="text-card-foreground">
        <Pressable
          onPress={onPress}
          accessibilityRole="button"
          className={cn("bg-card flex flex-col active:bg-muted", surfaceClass)}
        >
          {children}
        </Pressable>
      </TextClassContext.Provider>
    );
  }

  return <UICard className={surfaceClass}>{children}</UICard>;
}

export function H1({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <UIText
      role="heading"
      className={cn(
        "text-[26px] leading-8 font-bold tracking-tight text-foreground",
        className
      )}
    >
      {children}
    </UIText>
  );
}

export function H2({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <UIText className={cn("text-lg font-semibold text-foreground", className)}>
      {children}
    </UIText>
  );
}

export function Muted({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <UIText
      variant="muted"
      className={cn("text-muted-foreground", className)}
    >
      {children}
    </UIText>
  );
}

const BADGE_BRASS = {
  container: "bg-brass-soft border-transparent",
  text: "text-brass",
};
const BADGE_ACCENT = {
  container: "bg-accent border-transparent",
  text: "text-primary",
};
const BADGE_AMBER = {
  container: "bg-warning-soft border-transparent",
  text: "text-warning",
};
const BADGE_EMERALD = {
  container: "bg-success-soft border-transparent",
  text: "text-success",
};
const BADGE_ROSE = {
  container: "bg-destructive-soft border-transparent",
  text: "text-destructive",
};
const BADGE_MUTED = {
  container: "bg-muted border-transparent",
  text: "text-muted-foreground",
};

const BADGE_STYLES = new Map<string, { container: string; text: string }>([
  ["locked", BADGE_BRASS],
  ["funded", BADGE_BRASS],
  ["invited", BADGE_ACCENT],
  ["matched", BADGE_ACCENT],
  ["submitted", BADGE_AMBER],
  ["revision", BADGE_AMBER],
  ["cannot_check", BADGE_AMBER],
  ["paid", BADGE_EMERALD],
  ["completed", BADGE_EMERALD],
  ["pass", BADGE_EMERALD],
  ["met", BADGE_EMERALD],
  ["accepted", BADGE_EMERALD],
  ["confirmed", BADGE_EMERALD],
  ["disputed", BADGE_ROSE],
  ["ghosted", BADGE_ROSE],
  ["fail", BADGE_ROSE],
  ["not_met", BADGE_ROSE],
  ["draft", BADGE_MUTED],
  ["refunded", BADGE_MUTED],
  ["cancelled", BADGE_MUTED],
  ["transferred", BADGE_MUTED],
  ["no_verdict", BADGE_MUTED],
  ["declined", BADGE_MUTED],
  ["expired", BADGE_MUTED],
  ["withdrawn", BADGE_MUTED],
  ["closed", BADGE_MUTED],
]);

export function Badge({
  status,
  label,
  className,
}: {
  status: string;
  label?: string;
  className?: string;
}) {
  const key = status.toLowerCase();
  const tone = BADGE_STYLES.get(key) ?? BADGE_MUTED;
  const displayText = label ?? status.replace(/_/g, " ");

  return (
    <UIBadge
      variant="outline"
      className={cn(
        "self-start border-transparent px-2.5 py-1",
        tone.container,
        className
      )}
    >
      {key === "locked" ? (
        <Icon name="lock" size={12} color={colors.brass} />
      ) : null}
      <UIText className={cn("text-xs font-semibold capitalize", tone.text)}>
        {displayText}
      </UIText>
    </UIBadge>
  );
}

const BUTTON_VARIANTS = {
  primary: "default",
  secondary: "outline",
  danger: "destructive",
  ghost: "ghost",
} as const;

const BUTTON_SIZES = {
  md: "h-auto sm:h-auto min-h-12 py-2.5 px-4 rounded-xl",
  sm: "h-auto sm:h-auto min-h-11 py-2 px-3 rounded-lg",
} as const;

type UIButtonProps = React.ComponentProps<typeof UIButton>;

export function Button({
  title,
  children,
  variant = "primary",
  size = "md",
  icon,
  loading = false,
  disabled = false,
  onPress,
  className,
  accessibilityRole = "button",
  accessibilityLabel,
  accessibilityState,
}: {
  title?: string;
  children?: React.ReactNode;
  variant?: "primary" | "secondary" | "danger" | "ghost";
  size?: "md" | "sm";
  icon?: IconName;
  loading?: boolean;
  disabled?: boolean;
  onPress?: () => void;
  className?: string;
  accessibilityRole?: UIButtonProps["accessibilityRole"];
  accessibilityLabel?: string;
  accessibilityState?: UIButtonProps["accessibilityState"];
}) {
  const isDisabled = disabled || loading;
  const uiVariant = BUTTON_VARIANTS[variant];
  const iconColor =
    variant === "ghost"
      ? isDisabled
        ? colors.mutedForeground
        : colors.primary
      : variant === "secondary"
        ? colors.mutedForeground
        : colors.primaryForeground;
  const spinnerColor =
    variant === "ghost"
      ? colors.primary
      : variant === "secondary"
        ? colors.mutedForeground
        : colors.primaryForeground;

  return (
    <UIButton
      variant={uiVariant}
      size={size === "sm" ? "sm" : "default"}
      onPress={isDisabled ? undefined : onPress}
      disabled={isDisabled}
      accessibilityRole={accessibilityRole}
      accessibilityLabel={accessibilityLabel ?? title}
      accessibilityState={{
        ...accessibilityState,
        disabled: isDisabled,
        busy: loading,
      }}
      className={cn(
        BUTTON_SIZES[size],
        "shadow-none whitespace-normal",
        variant === "secondary" && "bg-card border-input",
        className
      )}
    >
      {loading ? (
        <ActivityIndicator size="small" color={spinnerColor} />
      ) : (
        <>
          {icon ? <Icon name={icon} size={18} color={iconColor} /> : null}
          <UIText
            className={cn(
              "font-semibold text-center shrink",
              variant === "ghost" && "text-primary"
            )}
          >
            {title ?? children}
          </UIText>
        </>
      )}
    </UIButton>
  );
}

/** 44x44 round secondary icon-only button for header and toolbar actions. */
export function IconButton({
  icon,
  label,
  onPress,
  loading = false,
  disabled = false,
  className,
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
    <UIButton
      variant="outline"
      size="icon"
      onPress={isDisabled ? undefined : onPress}
      disabled={isDisabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: isDisabled, busy: loading }}
      className={cn(
        "h-11 w-11 sm:h-11 sm:w-11 rounded-full bg-card border-input shadow-none",
        className
      )}
    >
      {loading ? (
        <ActivityIndicator size="small" color={colors.mutedForeground} />
      ) : (
        <Icon name={icon} size={20} color={colors.mutedForeground} />
      )}
    </UIButton>
  );
}

/** Centered empty state block with an icon, title, and action/copy slot. */
export function EmptyState({
  icon,
  title,
  children,
  className,
}: {
  icon: IconName;
  title: string;
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <View
      className={cn("items-center justify-center py-4 px-2 gap-3", className)}
    >
      <Icon name={icon} size={28} color={colors.mutedForeground} />
      <UIText className="text-base font-semibold text-foreground text-center">
        {title}
      </UIText>
      {children}
    </View>
  );
}

/** Sentence-case section header row with an optional leading icon and trailing node. */
export function SectionTitle({
  title,
  icon,
  right,
  className,
}: {
  title: string;
  icon?: IconName;
  right?: React.ReactNode;
  className?: string;
}) {
  return (
    <View
      className={cn("flex-row items-center justify-between gap-2", className)}
    >
      <View className="flex-row items-center gap-1.5 flex-1 min-w-0">
        {icon ? (
          <Icon name={icon} size={16} color={colors.mutedForeground} />
        ) : null}
        <UIText className="text-base font-semibold text-foreground flex-1 min-w-0">
          {title}
        </UIText>
      </View>
      {right ? <View className="shrink-0">{right}</View> : null}
    </View>
  );
}

/** Grouped list surface with hairlines between rows. */
export function ListGroup({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  const items = React.Children.toArray(children);

  return (
    <View
      className={cn(
        "bg-card rounded-2xl border border-border overflow-hidden",
        className
      )}
    >
      {items.map((child, index) => (
        <View
          key={React.isValidElement(child) && child.key != null ? child.key : index}
          className={index > 0 ? "border-t border-border" : undefined}
        >
          {child}
        </View>
      ))}
    </View>
  );
}

/** Single row inside a ListGroup (tappable with chevron when onPress is set). */
export function ListRow({
  title,
  subtitle,
  left,
  right,
  onPress,
  accessibilityLabel,
  children,
  className,
}: {
  title: string;
  subtitle?: string;
  left?: React.ReactNode;
  right?: React.ReactNode;
  onPress?: () => void;
  accessibilityLabel?: string;
  children?: React.ReactNode;
  className?: string;
}) {
  const content = (
    <View className="flex-row items-center gap-3">
      {left ? <View className="shrink-0">{left}</View> : null}
      <View className="flex-1 min-w-0 gap-0.5">
        <UIText className="text-sm font-semibold text-foreground">
          {title}
        </UIText>
        {subtitle ? (
          <UIText className="text-xs text-muted-foreground">{subtitle}</UIText>
        ) : null}
        {children}
      </View>
      {right ? <View className="shrink-0">{right}</View> : null}
      {onPress ? (
        <View className="shrink-0">
          <Icon name="chevron" size={16} color={colors.mutedForeground} />
        </View>
      ) : null}
    </View>
  );

  if (onPress) {
    return (
      <Pressable
        onPress={onPress}
        accessibilityRole="button"
        accessibilityLabel={accessibilityLabel ?? title}
        className={cn(
          "min-h-14 px-4 py-3.5 justify-center active:bg-muted",
          className
        )}
      >
        {content}
      </Pressable>
    );
  }

  return (
    <View className={cn("min-h-14 px-4 py-3.5 justify-center", className)}>
      {content}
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
  className,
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
      className={cn(
        "bg-card rounded-2xl border border-border p-3 min-h-[72px] justify-between gap-2 active:bg-muted",
        className
      )}
    >
      <View className="flex-row items-start justify-between gap-2">
        <View className="w-9 h-9 rounded-xl bg-accent items-center justify-center">
          <Icon name={icon} size={18} color={colors.primary} />
        </View>
        {showCount ? (
          <View className="bg-destructive rounded-full px-2 py-0.5 min-w-[20px] items-center justify-center">
            <UIText
              className="text-xs font-semibold text-destructive-foreground"
              style={{ fontVariant: ["tabular-nums"] }}
            >
              {count}
            </UIText>
          </View>
        ) : null}
      </View>
      <View className="gap-0.5 min-w-0">
        <UIText className="text-sm font-semibold text-foreground">{title}</UIText>
        {subtitle ? (
          <UIText className="text-xs text-muted-foreground">{subtitle}</UIText>
        ) : null}
      </View>
    </Pressable>
  );
}

export type StatTone = "slate" | "indigo" | "emerald" | "amber" | "rose";

const STAT_VALUE_TONES: Record<StatTone, string> = {
  slate: "text-foreground",
  indigo: "text-foreground",
  emerald: "text-success",
  amber: "text-foreground",
  rose: "text-destructive",
};

/** Compact summary stat card with a label and tabular value. */
export function StatTile({
  label,
  value,
  icon: _icon,
  tone = "slate",
  className,
}: {
  label: string;
  value: string | number;
  icon?: IconName;
  tone?: StatTone;
  className?: string;
}) {
  return (
    <View
      className={cn(
        "bg-card rounded-2xl border border-border p-3.5 gap-1.5 min-w-0",
        className
      )}
    >
      <UIText className="text-xs text-muted-foreground">{label}</UIText>
      <UIText
        className={cn("text-lg font-bold", STAT_VALUE_TONES[tone])}
        style={{ fontVariant: ["tabular-nums"] }}
      >
        {value}
      </UIText>
    </View>
  );
}

export function ErrorBox({
  message,
  children,
  className,
}: {
  message: string;
  children?: React.ReactNode;
  className?: string;
}) {
  if (!message) return null;

  return (
    <View
      className={cn(
        "bg-destructive/10 border border-destructive/30 rounded-xl p-4",
        children ? "gap-3" : undefined,
        className
      )}
    >
      <UIText className="text-sm font-medium text-destructive">{message}</UIText>
      {children}
    </View>
  );
}

export function Loading({
  message = "Loading...",
  className,
}: {
  message?: string;
  className?: string;
}) {
  return (
    <View className={cn("py-12 items-center justify-center gap-3", className)}>
      <ActivityIndicator size="large" color={colors.primary} />
      <UIText variant="muted" className="text-muted-foreground">
        {message}
      </UIText>
    </View>
  );
}
