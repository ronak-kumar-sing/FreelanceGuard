import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { Button, Card, ErrorBox, Muted } from "./ui";
import { Icon } from "./icon";
import { api, ApiError } from "../lib/api";
import { formatDate } from "../lib/format";
import { useSession } from "../lib/session";
import {
  AssistantFinding,
  AssistantRunOut,
  AssistantRunStatus,
  parseAssistantFindings,
} from "../lib/types";
import { colors } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { Text } from "@/components/reusables/text";

interface DealAssistantProps {
  dealId: string;
  userRole: "client" | "freelancer" | "viewer";
  refreshKey?: number;
  onChanged?: () => Promise<void> | void;
}

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    return err.message;
  }
  if (err instanceof Error) {
    return err.message;
  }
  return fallback;
}

function AssistantStatusBadge({ status }: { status: AssistantRunStatus }) {
  let bg = "bg-muted";
  let textColor = "text-muted-foreground";

  if (status === "running") {
    bg = "bg-accent";
    textColor = "text-primary";
  } else if (status === "waiting") {
    bg = "bg-warning-soft";
    textColor = "text-warning";
  } else if (status === "done") {
    bg = "bg-success-soft";
    textColor = "text-success";
  } else if (status === "failed") {
    bg = "bg-destructive-soft";
    textColor = "text-destructive";
  }

  return (
    <View className={cn("self-start px-2.5 py-0.5 rounded-full", bg)}>
      <Text className={cn("text-xs font-semibold capitalize", textColor)}>
        {status.replace(/_/g, " ")}
      </Text>
    </View>
  );
}

function formatOutcome(outcome: Record<string, unknown> | null): string {
  if (!outcome) return "";
  const parts: string[] = [];

  if (typeof outcome.text_source === "string") {
    if (outcome.text_source === "ai") {
      parts.push("AI text");
    } else if (outcome.text_source === "template") {
      parts.push("Template text");
    } else {
      parts.push(outcome.text_source);
    }
  }

  if (typeof outcome.approved === "number") {
    parts.push(`${outcome.approved} approved`);
  }

  if (typeof outcome.rejected === "number") {
    parts.push(`${outcome.rejected} rejected`);
  }

  for (const [key, value] of Object.entries(outcome)) {
    if (
      key === "text_source" ||
      key === "approved" ||
      key === "rejected" ||
      value === null ||
      value === undefined
    ) {
      continue;
    }
    parts.push(`${key.replace(/_/g, " ")}: ${String(value)}`);
  }

  return parts.join(" · ");
}

function formatFindingDetail(finding: AssistantFinding): string {
  const nums = finding.numbers;

  if (finding.code === "abandonment") {
    const days = typeof nums.days_overdue === "number" ? nums.days_overdue : null;
    return days !== null ? `${days} days overdue` : "";
  }

  if (finding.code === "overdue") {
    const days = typeof nums.days_late === "number" ? nums.days_late : null;
    const due = typeof nums.due_date === "string" ? formatDate(nums.due_date) : "";
    const parts: string[] = [];
    if (days !== null) parts.push(`${days} ${days === 1 ? "day" : "days"} late`);
    if (due) parts.push(`due ${due}`);
    return parts.join(" · ");
  }

  if (finding.code === "due_soon") {
    const days = typeof nums.days_left === "number" ? nums.days_left : null;
    const due = typeof nums.due_date === "string" ? formatDate(nums.due_date) : "";
    const parts: string[] = [];
    if (days !== null) {
      parts.push(
        days === 0 ? "Due today" : `Due in ${days} ${days === 1 ? "day" : "days"}`
      );
    }
    if (due) parts.push(due);
    return parts.join(" · ");
  }

  if (finding.code === "checkin_missed") {
    const silent = typeof nums.days_silent === "number" ? nums.days_silent : null;
    const every =
      typeof nums.check_in_every_days === "number"
        ? nums.check_in_every_days
        : null;
    if (silent !== null && every !== null) {
      return `${silent} days silent (check-in every ${every} days)`;
    }
    if (silent !== null) {
      return `${silent} days silent`;
    }
    return "";
  }

  if (finding.code === "review_waiting") {
    const days = typeof nums.days_waiting === "number" ? nums.days_waiting : null;
    const autoDate =
      typeof nums.auto_release_on === "string"
        ? formatDate(nums.auto_release_on)
        : "";
    const parts: string[] = [];
    if (days !== null) parts.push(`Waiting ${days} ${days === 1 ? "day" : "days"}`);
    if (autoDate) parts.push(`auto-release ${autoDate}`);
    return parts.join(" · ");
  }

  return Object.entries(nums)
    .filter(([, val]) => val !== null && val !== undefined)
    .map(([key, val]) => `${key.replace(/_/g, " ")}: ${String(val)}`)
    .join(" · ");
}

export function DealAssistant({
  dealId,
  userRole,
  refreshKey = 0,
  onChanged,
}: DealAssistantProps) {
  const { user } = useSession();

  const [runs, setRuns] = useState<AssistantRunOut[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [running, setRunning] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadRuns = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);

    try {
      const data = await api<AssistantRunOut[]>(
        `/deals/${dealId}/assistant/runs`
      );
      const sorted = [...(data || [])].sort(
        (a, b) =>
          new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
      );
      setRuns(sorted);
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to load assistant runs."));
    } finally {
      setLoading(false);
    }
  }, [dealId, user?.id]);

  useEffect(() => {
    void loadRuns();
  }, [loadRuns, refreshKey]);

  if (!user) {
    return null;
  }

  const canRun = userRole === "client" || userRole === "freelancer";

  const handleRunAssistant = async () => {
    if (!canRun || running) return;
    setRunning(true);
    setError(null);

    try {
      await api<AssistantRunOut>(`/deals/${dealId}/assistant/runs`, {
        method: "POST",
      });
      await loadRuns();
      if (onChanged) {
        await onChanged();
      }
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to run the Deal Assistant."));
    } finally {
      setRunning(false);
    }
  };

  const newestRun = runs[0] ?? null;
  const newestFindings = newestRun
    ? parseAssistantFindings(newestRun.findings)
    : [];

  return (
    <Card className="gap-4">
      <View className="gap-1">
        <View className="flex-row items-center gap-2">
          <Icon name="ai" size={18} color={colors.primary} />
          <Text className="text-base font-semibold text-foreground">
            Deal Assistant
          </Text>
        </View>
        <Muted>
          The assistant only drafts reminders. Nothing is sent until the right
          person approves.
        </Muted>
      </View>

      {canRun && (
        <View className="items-start">
          <Button
            variant="secondary"
            onPress={() => {
              void handleRunAssistant();
            }}
            loading={running}
            disabled={running}
            title="Run the Deal Assistant"
          />
        </View>
      )}

      {running && (
        <View className="bg-accent border border-primary/20 rounded-xl p-3.5 flex-row items-center gap-3">
          <ActivityIndicator size="small" color={colors.primary} />
          <Text className="text-sm font-medium text-primary flex-1 min-w-0">
            The local AI is working. This can take up to a minute.
          </Text>
        </View>
      )}

      {error ? <ErrorBox message={error} /> : null}

      {loading && runs.length === 0 ? (
        <View className="py-4 items-center justify-center">
          <ActivityIndicator size="small" color={colors.primary} />
          <Muted className="text-xs mt-1">Loading assistant runs...</Muted>
        </View>
      ) : runs.length === 0 ? (
        <Muted className="text-xs">No assistant runs yet.</Muted>
      ) : (
        <View className="gap-4 pt-3 border-t border-border">
          {newestFindings.length > 0 && (
            <View className="gap-2.5">
              <Text className="text-sm font-semibold text-foreground">
                Latest findings
              </Text>
              <View className="gap-2.5">
                {newestFindings.map((finding, idx) => {
                  const detail = formatFindingDetail(finding);
                  return (
                    <View
                      key={`${finding.milestone_id}-${finding.code}-${idx}`}
                      className={cn(
                        "gap-1",
                        idx > 0 && "border-t border-border pt-2.5"
                      )}
                    >
                      <View className="flex-row items-center justify-between gap-2 flex-wrap">
                        <Text className="text-sm font-semibold text-foreground flex-1 min-w-0">
                          {finding.position > 0
                            ? `Milestone ${finding.position}: `
                            : ""}
                          {finding.title}
                        </Text>
                        <View className="bg-accent px-2.5 py-0.5 rounded-full">
                          <Text className="text-xs font-medium text-primary capitalize">
                            {finding.code.replace(/_/g, " ")}
                          </Text>
                        </View>
                      </View>
                      {detail ? (
                        <Text className="text-xs text-muted-foreground">
                          {detail}
                        </Text>
                      ) : null}
                    </View>
                  );
                })}
              </View>
            </View>
          )}

          <View
            className={cn(
              "gap-2.5",
              newestFindings.length > 0 && "border-t border-border pt-3"
            )}
          >
            <Text className="text-sm font-semibold text-foreground">
              Past runs
            </Text>
            <View className="gap-2.5">
              {runs.map((run, idx) => {
                const findingCount = Array.isArray(run.findings)
                  ? run.findings.length
                  : 0;
                const outcomeText = formatOutcome(run.outcome);

                return (
                  <View
                    key={run.id}
                    className={cn(
                      "gap-1.5",
                      idx > 0 && "border-t border-border pt-2.5"
                    )}
                  >
                    <View className="flex-row items-center justify-between gap-2 flex-wrap">
                      <AssistantStatusBadge status={run.status} />
                      <Text className="text-xs text-muted-foreground">
                        {formatDate(run.created_at)}
                      </Text>
                    </View>
                    <View className="flex-row items-center flex-wrap gap-2">
                      <Text
                        className="text-xs font-semibold text-foreground"
                        style={{ fontVariant: ["tabular-nums"] }}
                      >
                        {findingCount}{" "}
                        {findingCount === 1 ? "finding" : "findings"}
                      </Text>
                      {outcomeText ? (
                        <Text className="text-xs text-muted-foreground">
                          · {outcomeText}
                        </Text>
                      ) : null}
                    </View>
                  </View>
                );
              })}
            </View>
          </View>
        </View>
      )}
    </Card>
  );
}
