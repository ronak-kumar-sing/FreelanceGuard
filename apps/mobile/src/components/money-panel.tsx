import React from "react";
import { View } from "react-native";
import { Text as UIText } from "@/components/reusables/text";
import { colors } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { Icon } from "./icon";

export type MoneySegment = {
  key: string;
  label: string;
  value: number;
  text: string;
  tone: "paid" | "escrow" | "open";
};

const SEGMENT_TONES: Record<MoneySegment["tone"], string> = {
  escrow: "bg-brass-bright",
  paid: "bg-ink-foreground",
  open: "bg-ink-border",
};

function safeSegmentValue(value: number): number {
  return Number.isFinite(value) && value > 0 ? value : 0;
}

/** Navy money panel showing an escrow figure, segmented rail, and legend. */
export function MoneyPanel({
  label,
  amount,
  segments,
  note,
  className,
}: {
  label: string;
  amount: string;
  segments: MoneySegment[];
  note?: string;
  className?: string;
}) {
  const railSegments = segments
    .map((segment) => ({
      ...segment,
      safeValue: safeSegmentValue(segment.value),
    }))
    .filter((segment) => segment.safeValue > 0);

  return (
    <View className={cn("bg-ink rounded-2xl p-5 gap-3.5", className)}>
      <View className="gap-1">
        <View className="flex-row items-center gap-1.5">
          <Icon name="lock" size={14} color={colors.brassBright} />
          <UIText className="text-sm text-ink-muted flex-1 min-w-0">
            {label}
          </UIText>
        </View>
        <UIText
          className="text-[34px] leading-10 font-bold text-ink-foreground"
          style={{ fontVariant: ["tabular-nums"] }}
          numberOfLines={1}
          adjustsFontSizeToFit
          minimumFontScale={0.6}
        >
          {amount}
        </UIText>
      </View>

      <View
        className="flex-row items-center h-1.5 w-full"
        style={{ gap: 3 }}
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
      >
        {railSegments.length === 0 ? (
          <View className="flex-1 h-full rounded-full bg-ink-border" />
        ) : (
          railSegments.map((segment) => (
            <View
              key={segment.key}
              className={cn(
                "h-full rounded-full",
                SEGMENT_TONES[segment.tone]
              )}
              style={{ flex: segment.safeValue }}
            />
          ))
        )}
      </View>

      {segments.length > 0 ? (
        <View className="flex-row flex-wrap gap-x-4 gap-y-2.5">
          {segments.map((segment) => (
            <View key={segment.key} className="min-w-[80px] flex-1 gap-0.5">
              <View className="flex-row items-center gap-1.5 min-w-0">
                <View
                  className={cn(
                    "w-2 h-2 rounded-full shrink-0",
                    SEGMENT_TONES[segment.tone]
                  )}
                />
                <UIText
                  numberOfLines={1}
                  className="text-xs text-ink-muted shrink"
                >
                  {segment.label}
                </UIText>
              </View>
              <UIText
                className="text-sm font-semibold text-ink-foreground"
                style={{ fontVariant: ["tabular-nums"] }}
                numberOfLines={1}
                adjustsFontSizeToFit
                minimumFontScale={0.65}
              >
                {segment.text}
              </UIText>
            </View>
          ))}
        </View>
      ) : null}

      {note ? (
        <UIText className="text-xs text-ink-muted">{note}</UIText>
      ) : null}
    </View>
  );
}
