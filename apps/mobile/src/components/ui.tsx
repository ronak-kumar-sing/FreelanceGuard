import React from "react";
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  Text,
  View,
} from "react-native";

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
      contentContainerClassName="items-center p-4 sm:p-6"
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
        className={`bg-white rounded-xl p-5 border border-slate-200 shadow-sm active:opacity-80 ${className}`}
      >
        {children}
      </Pressable>
    );
  }

  return (
    <View
      className={`bg-white rounded-xl p-5 border border-slate-200 shadow-sm ${className}`}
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
  loading = false,
  disabled = false,
  onPress,
  className = "",
}: {
  title?: string;
  children?: React.ReactNode;
  variant?: "primary" | "secondary" | "danger";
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

  return (
    <Pressable
      onPress={isDisabled ? undefined : onPress}
      disabled={isDisabled}
      className={`px-4 py-2.5 rounded-xl flex-row items-center justify-center ${bgClass} ${className}`}
    >
      {loading ? (
        <ActivityIndicator
          size="small"
          color={variant === "secondary" ? "#64748b" : "#ffffff"}
        />
      ) : (
        <Text className={`font-semibold text-sm ${textClass}`}>
          {title ?? children}
        </Text>
      )}
    </Pressable>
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
