import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, Pressable, View } from "react-native";
import { Button, Card, ErrorBox, Label, Muted, Textarea } from "./ui";
import { Icon } from "./icon";
import { api, ApiError } from "../lib/api";
import { formatDate } from "../lib/format";
import { useSession } from "../lib/session";
import {
  ChangeLabel,
  ChangeRequestDecision,
  ChangeRequestIn,
  ChangeRequestOut,
  ChangeRequestStatus,
  DecisionIn,
  MilestoneStateOut,
} from "../lib/types";
import { colors } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { Text } from "@/components/reusables/text";

interface ChangeRequestsProps {
  dealId: string;
  milestones: MilestoneStateOut[];
  userRole: "client" | "freelancer" | "viewer";
  isLocked: boolean;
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

function ChangeRequestStatusBadge({ status }: { status: ChangeRequestStatus }) {
  let bg = "bg-muted";
  let textColor = "text-foreground";
  let label = "Pending";

  if (status === "pending") {
    bg = "bg-warning-soft";
    textColor = "text-warning";
    label = "Pending";
  } else if (status === "accepted_revision") {
    bg = "bg-success-soft";
    textColor = "text-success";
    label = "Accepted revision";
  } else if (status === "accepted_new_work") {
    bg = "bg-success-soft";
    textColor = "text-success";
    label = "Accepted new work";
  } else if (status === "rejected") {
    bg = "bg-destructive-soft";
    textColor = "text-destructive";
    label = "Rejected";
  }

  return (
    <View className={cn("self-start px-2.5 py-1 rounded-full", bg)}>
      <Text className={cn("text-xs font-semibold", textColor)}>{label}</Text>
    </View>
  );
}

function formatAiLabel(label: ChangeLabel): string {
  return label === "revision" ? "Revision" : "New work";
}

export function ChangeRequests({
  dealId,
  milestones,
  userRole,
  isLocked,
  onChanged,
}: ChangeRequestsProps) {
  const { user } = useSession();

  const [requests, setRequests] = useState<ChangeRequestOut[]>([]);
  const [aiErrorsById, setAiErrorsById] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const eligibleMilestones = milestones.filter(
    (m) =>
      m.status !== "paid" &&
      m.status !== "refunded" &&
      m.status !== "transferred"
  );

  const [selectedMilestoneId, setSelectedMilestoneId] = useState<string>(
    eligibleMilestones[0]?.id ?? ""
  );
  const [text, setText] = useState<string>("");
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const [decidingId, setDecidingId] = useState<string | null>(null);
  const [decidingAction, setDecidingAction] =
    useState<ChangeRequestDecision | null>(null);
  const [decisionErrors, setDecisionErrors] = useState<Record<string, string>>(
    {}
  );

  useEffect(() => {
    const stillValid = eligibleMilestones.some(
      (m) => m.id === selectedMilestoneId
    );
    if (!stillValid) {
      setSelectedMilestoneId(eligibleMilestones[0]?.id ?? "");
    }
  }, [milestones, selectedMilestoneId]);

  const loadRequests = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setLoadError(null);

    try {
      const data = await api<ChangeRequestOut[]>(
        `/deals/${dealId}/change-requests`
      );
      const sorted = [...(data || [])].sort(
        (a, b) =>
          new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
      );
      setRequests(sorted);
    } catch (err: unknown) {
      setLoadError(getErrorMessage(err, "Failed to load change requests."));
    } finally {
      setLoading(false);
    }
  }, [dealId, user?.id]);

  useEffect(() => {
    void loadRequests();
  }, [loadRequests]);

  if (!user) {
    return null;
  }

  const canSubmit =
    isLocked && (userRole === "client" || userRole === "freelancer");
  const trimmedText = text.trim();
  const isTextValid = trimmedText.length >= 1 && trimmedText.length <= 2000;

  const handleSubmit = async () => {
    if (!canSubmit || submitting || !selectedMilestoneId || !isTextValid) {
      return;
    }

    setSubmitting(true);
    setSubmitError(null);

    const payload: ChangeRequestIn = {
      milestone_id: selectedMilestoneId,
      text: trimmedText,
    };

    try {
      const created = await api<ChangeRequestOut>(
        `/deals/${dealId}/change-requests`,
        {
          method: "POST",
          json: payload,
        }
      );

      if (created.ai_error) {
        const errorText = created.ai_error;
        setAiErrorsById((prev) => ({ ...prev, [created.id]: errorText }));
      }
      setText("");
      await loadRequests();
      if (onChanged) {
        await onChanged();
      }
    } catch (err: unknown) {
      setSubmitError(
        getErrorMessage(err, "Failed to send change request.")
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleDecision = async (
    crId: string,
    decision: ChangeRequestDecision
  ) => {
    if (decidingId !== null) return;
    setDecidingId(crId);
    setDecidingAction(decision);
    setDecisionErrors((prev) => ({ ...prev, [crId]: "" }));

    const payload: DecisionIn = { decision };

    try {
      await api<ChangeRequestOut>(
        `/deals/${dealId}/change-requests/${crId}/decision`,
        {
          method: "POST",
          json: payload,
        }
      );
      await loadRequests();
      if (onChanged) {
        await onChanged();
      }
    } catch (err: unknown) {
      setDecisionErrors((prev) => ({
        ...prev,
        [crId]: getErrorMessage(err, "Failed to submit decision."),
      }));
    } finally {
      setDecidingId(null);
      setDecidingAction(null);
    }
  };

  return (
    <Card className="gap-4">
      <View className="gap-1">
        <View className="flex-row items-center gap-2">
          <Icon name="ai" size={18} color={colors.primary} />
          <Text className="text-base font-semibold text-foreground">
            Change requests
          </Text>
        </View>
        <Muted>The AI suggests a label. The other person decides.</Muted>
      </View>

      {canSubmit && (
        <View className="border-t border-border pt-4 gap-3">
          {eligibleMilestones.length === 0 ? (
            <Muted className="text-xs">
              No open milestones available for change requests.
            </Muted>
          ) : (
            <>
              <View className="gap-1.5">
                <Label>Milestone</Label>
                <View className="flex-row flex-wrap gap-2">
                  {eligibleMilestones.map((m) => {
                    const isSelected = m.id === selectedMilestoneId;
                    return (
                      <Pressable
                        key={m.id}
                        onPress={() => setSelectedMilestoneId(m.id)}
                        disabled={submitting}
                        accessibilityRole="button"
                        accessibilityLabel={`Milestone ${m.position}`}
                        accessibilityState={{
                          selected: isSelected,
                          disabled: submitting,
                        }}
                        className={cn(
                          "min-h-11 px-3.5 py-2 rounded-full border justify-center",
                          isSelected
                            ? "bg-primary border-primary active:opacity-90"
                            : "bg-card border-input active:bg-muted"
                        )}
                      >
                        <Text
                          className={cn(
                            "text-xs font-semibold",
                            isSelected
                              ? "text-primary-foreground"
                              : "text-foreground"
                          )}
                        >
                          Milestone {m.position}
                        </Text>
                      </Pressable>
                    );
                  })}
                </View>
              </View>

              <View className="gap-1.5">
                <View className="flex-row items-center justify-between gap-2">
                  <Label>Requested change</Label>
                  <Text
                    className="text-xs text-muted-foreground"
                    style={{ fontVariant: ["tabular-nums"] }}
                  >
                    {trimmedText.length}/2000
                  </Text>
                </View>
                <Textarea
                  value={text}
                  onChangeText={setText}
                  placeholder="Describe the change you want to request..."
                  multiline
                  numberOfLines={4}
                  maxLength={2000}
                  editable={!submitting}
                  textAlignVertical="top"
                  accessibilityLabel="Requested change"
                  className="min-h-[96px] rounded-xl bg-card shadow-none"
                />
              </View>

              {submitError ? <ErrorBox message={submitError} /> : null}

              {submitting && (
                <View className="bg-accent border border-primary/20 rounded-xl p-3.5 flex-row items-center gap-3">
                  <ActivityIndicator size="small" color={colors.primary} />
                  <Text className="text-sm font-medium text-primary flex-1 min-w-0">
                    The local AI is working. This can take up to a minute.
                  </Text>
                </View>
              )}

              <View className="items-start">
                <Button
                  variant="primary"
                  onPress={() => {
                    void handleSubmit();
                  }}
                  loading={submitting}
                  disabled={
                    submitting || !selectedMilestoneId || !isTextValid
                  }
                  title="Send change request"
                />
              </View>
            </>
          )}
        </View>
      )}

      {loadError ? <ErrorBox message={loadError} /> : null}

      {loading && requests.length === 0 ? (
        <View className="py-4 items-center justify-center">
          <ActivityIndicator size="small" color={colors.primary} />
          <Muted className="text-xs mt-1">Loading change requests...</Muted>
        </View>
      ) : requests.length === 0 ? (
        <Muted className="text-xs">No change requests yet.</Muted>
      ) : (
        <View className="gap-4">
          {requests.map((cr) => {
            const milestone = milestones.find((m) => m.id === cr.milestone_id);
            const milestoneLabel = milestone
              ? `Milestone ${milestone.position}`
              : "Milestone";
            const aiError = cr.ai_error || aiErrorsById[cr.id] || null;
            const hasAiResult =
              cr.ai_label !== null ||
              cr.ai_reason !== null ||
              cr.ai_confidence !== null;
            const canDecide =
              cr.status === "pending" &&
              (userRole === "client" || userRole === "freelancer") &&
              user.id !== cr.requested_by_id;
            const decError = decisionErrors[cr.id];
            const isDecidingThis = decidingId === cr.id;

            return (
              <View
                key={cr.id}
                className="border-t border-border pt-4 gap-2.5"
              >
                <View className="flex-row items-center justify-between flex-wrap gap-2">
                  <View className="flex-row items-center gap-2 flex-wrap">
                    <Text className="text-xs font-semibold text-primary">
                      {milestoneLabel}
                    </Text>
                    <Text className="text-xs text-muted-foreground">
                      {formatDate(cr.created_at)}
                    </Text>
                  </View>
                  <ChangeRequestStatusBadge status={cr.status} />
                </View>

                <Text className="text-sm text-foreground leading-relaxed">
                  {cr.text}
                </Text>

                {hasAiResult && (
                  <View className="border-l-2 border-primary/30 pl-3 gap-1.5">
                    <View className="flex-row items-center gap-1.5">
                      <Icon name="ai" size={14} color={colors.primary} />
                      <Text className="text-xs font-semibold text-foreground">
                        AI label (advice)
                      </Text>
                    </View>
                    <View className="flex-row items-center gap-2 flex-wrap">
                      {cr.ai_label ? (
                        <View className="bg-accent px-2.5 py-0.5 rounded-full">
                          <Text className="text-xs font-semibold text-primary">
                            {formatAiLabel(cr.ai_label)}
                          </Text>
                        </View>
                      ) : null}
                      {cr.ai_confidence !== null ? (
                        <Text
                          className="text-xs font-medium text-muted-foreground"
                          style={{ fontVariant: ["tabular-nums"] }}
                        >
                          {cr.ai_confidence}% confidence
                        </Text>
                      ) : null}
                    </View>
                    {cr.ai_reason ? (
                      <Text className="text-xs text-foreground leading-relaxed">
                        {cr.ai_reason}
                      </Text>
                    ) : null}
                  </View>
                )}

                {aiError ? (
                  <View className="bg-warning-soft border border-warning/20 rounded-xl p-3 flex-row items-start gap-2">
                    <Icon name="warning" size={16} color={colors.warning} />
                    <Text className="text-xs font-medium text-warning flex-1 min-w-0">
                      {aiError}
                    </Text>
                  </View>
                ) : null}

                {canDecide && (
                  <View className="pt-2 gap-2">
                    <View className="flex-row flex-wrap items-center gap-2">
                      <Button
                        variant="primary"
                        onPress={() => {
                          void handleDecision(cr.id, "accepted_revision");
                        }}
                        loading={
                          isDecidingThis &&
                          decidingAction === "accepted_revision"
                        }
                        disabled={decidingId !== null}
                        title="Accept as revision"
                      />
                      <Button
                        variant="secondary"
                        onPress={() => {
                          void handleDecision(cr.id, "accepted_new_work");
                        }}
                        loading={
                          isDecidingThis &&
                          decidingAction === "accepted_new_work"
                        }
                        disabled={decidingId !== null}
                        title="Accept as new work"
                      />
                      <Button
                        variant="ghost"
                        onPress={() => {
                          void handleDecision(cr.id, "rejected");
                        }}
                        loading={isDecidingThis && decidingAction === "rejected"}
                        disabled={decidingId !== null}
                        accessibilityLabel="Reject"
                      >
                        <Text className="text-sm font-semibold text-destructive">
                          Reject
                        </Text>
                      </Button>
                    </View>
                    {decError ? <ErrorBox message={decError} /> : null}
                  </View>
                )}
              </View>
            );
          })}
        </View>
      )}
    </Card>
  );
}
