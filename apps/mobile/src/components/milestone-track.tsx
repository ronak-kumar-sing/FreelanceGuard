import React from "react";
import { View } from "react-native";
import { cn } from "@/lib/utils";

function segmentTone(status: string): string {
  switch (status.toLowerCase()) {
    case "paid":
      return "bg-success";
    case "funded":
      return "bg-brass-bright";
    case "submitted":
    case "revision":
      return "bg-warning";
    case "disputed":
    case "ghosted":
      return "bg-destructive";
    default:
      return "bg-border";
  }
}

/** Segmented progress bar showing milestone statuses in order. */
export function MilestoneTrack({
  statuses,
  className,
}: {
  statuses: string[];
  className?: string;
}) {
  if (statuses.length === 0) return null;

  const total = statuses.length;
  const paidCount = statuses.filter((s) => s.toLowerCase() === "paid").length;
  const unit = total === 1 ? "milestone" : "milestones";

  return (
    <View
      accessibilityRole="image"
      accessibilityLabel={`${paidCount} of ${total} ${unit} paid`}
      className={cn("flex-row items-center h-1 w-full", className)}
      style={{ gap: 3 }}
    >
      {statuses.map((status, index) => (
        <View
          key={index}
          className={cn("flex-1 h-full rounded-full", segmentTone(status))}
        />
      ))}
    </View>
  );
}
