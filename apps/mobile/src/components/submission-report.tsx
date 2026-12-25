import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { Badge, Button, ErrorBox, Muted } from "./ui";
import { Icon } from "./icon";
import { api, ApiError } from "../lib/api";
import {
  AiDocumentOut,
  MilestoneStatus,
  parseSubmissionCheckContent,
  SubmissionCheckContent,
  SubmissionOut,
} from "../lib/types";
import { formatDate } from "../lib/format";
import { useSession } from "../lib/session";
import { colors } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { Text } from "@/components/reusables/text";

interface SubmissionReportProps {
  dealId: string;
  milestoneId: string;
  milestoneStatus: MilestoneStatus;
  userRole: "client" | "freelancer" | "viewer";
  onReloadDeal?: () => Promise<void> | void;
}

export function SubmissionReport({
  dealId,
  milestoneId,
  milestoneStatus,
  userRole,
  onReloadDeal,
}: SubmissionReportProps) {
  const { user } = useSession();
  const [loading, setLoading] = useState<boolean>(true);
  const [checking, setChecking] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [submissions, setSubmissions] = useState<SubmissionOut[]>([]);
  const [checkDoc, setCheckDoc] = useState<AiDocumentOut | null>(null);

  const loadData = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);
    try {
      const [docsRes, subsRes] = await Promise.all([
        api<AiDocumentOut[]>(`/deals/${dealId}/documents`),
        api<SubmissionOut[]>(
          `/deals/${dealId}/milestones/${milestoneId}/submissions`
        ),
      ]);

      const subs = subsRes || [];
      setSubmissions(subs);

      const relevantDocs = (docsRes || []).filter(
        (d) => d.kind === "submission_check" && d.milestone_id === milestoneId
      );
      relevantDocs.sort(
        (a, b) =>
          new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
      );
      setCheckDoc(relevantDocs[0] || null);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to load submission data.");
      }
    } finally {
      setLoading(false);
    }
  }, [dealId, milestoneId, milestoneStatus, user?.id]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleRunAiCheck = async () => {
    if (checking) return;
    setChecking(true);
    setError(null);

    try {
      const latestSub = submissions[0];
      await api<AiDocumentOut>(
        `/deals/${dealId}/milestones/${milestoneId}/submission-check`,
        {
          method: "POST",
          json: { submission_id: latestSub ? latestSub.id : null },
        }
      );

      await loadData();
      if (onReloadDeal) {
        await onReloadDeal();
      }
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to run submission check.");
      }
    } finally {
      setChecking(false);
    }
  };

  const latestSub = submissions.length > 0 ? submissions[0] : null;
  const report: SubmissionCheckContent | null = checkDoc
    ? parseSubmissionCheckContent(checkDoc.content)
    : null;

  const canRunCheck =
    milestoneStatus === "submitted" &&
    (userRole === "client" || userRole === "freelancer");

  // Extract injection warning details
  let injectionWarningText = "";
  if (report?.injection_warning) {
    if (typeof report.injection_warning === "string") {
      injectionWarningText = report.injection_warning;
    } else if (typeof report.injection_warning === "object") {
      if (report.injection_warning.text) {
        injectionWarningText = report.injection_warning.text;
      } else if (
        report.injection_warning.flags &&
        report.injection_warning.flags.length > 0
      ) {
        const previews = report.injection_warning.flags
          .map((f) => (f.preview ? f.preview : ""))
          .filter(Boolean);
        if (previews.length > 0) {
          injectionWarningText = previews.join(" | ");
        }
      }
    }
  }

  if (loading && !latestSub && !checkDoc) {
    return (
      <View className="py-4 items-center justify-center">
        <ActivityIndicator size="small" color={colors.primary} />
        <Muted className="text-xs mt-1">Loading submission report...</Muted>
      </View>
    );
  }

  return (
    <View className="gap-3">
      {/* Latest round info */}
      {latestSub ? (
        <View className="gap-2">
          <View className="flex-row items-center justify-between flex-wrap gap-1">
            <Text className="text-sm font-semibold text-foreground">
              Latest delivery · Round {latestSub.round}
            </Text>
            <Text className="text-xs text-muted-foreground">
              {formatDate(latestSub.created_at)}
            </Text>
          </View>

          {latestSub.note ? (
            <Text className="text-sm text-foreground">
              <Text className="text-sm font-semibold text-foreground">
                Note:{" "}
              </Text>
              {latestSub.note}
            </Text>
          ) : (
            <Text className="text-xs text-muted-foreground italic">
              No note included
            </Text>
          )}

          {latestSub.files && latestSub.files.length > 0 ? (
            <View className="flex-row flex-wrap items-center gap-1.5">
              <Text className="text-xs font-semibold text-muted-foreground">
                Delivered files:
              </Text>
              {latestSub.files.map((file) => (
                <View
                  key={file.id}
                  className="flex-row items-center gap-1.5 bg-muted rounded-md px-2 py-1"
                >
                  <Icon
                    name="document"
                    size={14}
                    color={colors.mutedForeground}
                  />
                  <Text className="text-xs font-mono text-foreground">
                    {file.filename}
                  </Text>
                </View>
              ))}
            </View>
          ) : null}
        </View>
      ) : (
        <Muted className="text-xs italic">No delivery submitted yet.</Muted>
      )}

      {/* Run AI check button */}
      {canRunCheck && (
        <View className="items-start">
          <Button
            variant="secondary"
            onPress={handleRunAiCheck}
            loading={checking}
            disabled={checking || submissions.length === 0}
            title="Run AI check"
          />
        </View>
      )}

      {/* Waiting banner */}
      {checking && (
        <View className="bg-accent border border-primary/20 rounded-xl p-3.5 flex-row items-center gap-3">
          <ActivityIndicator size="small" color={colors.primary} />
          <Text className="text-sm font-medium text-primary flex-1 min-w-0">
            The local AI is checking the work against the contract. This can take
            1–2 minutes.
          </Text>
        </View>
      )}

      {error ? <ErrorBox message={error} /> : null}

      {/* Report view */}
      {report && (
        <View className="border-t border-border pt-3 gap-3">
          <View className="flex-row items-center justify-between flex-wrap gap-2">
            <View className="flex-row items-center gap-1.5">
              <Icon name="ai" size={16} color={colors.primary} />
              <Text className="text-base font-semibold text-foreground">
                AI Submission Check
              </Text>
            </View>
            {report.summary && (
              <View className="flex-row items-center gap-2 flex-wrap">
                <Text
                  className="text-xs text-success font-semibold"
                  style={{ fontVariant: ["tabular-nums"] }}
                >
                  {report.summary.met} met
                </Text>
                <Text className="text-xs text-muted-foreground">·</Text>
                <Text
                  className="text-xs text-destructive font-semibold"
                  style={{ fontVariant: ["tabular-nums"] }}
                >
                  {report.summary.not_met} not met
                </Text>
                {report.summary.cannot_check > 0 && (
                  <>
                    <Text className="text-xs text-muted-foreground">·</Text>
                    <Text
                      className="text-xs text-warning font-semibold"
                      style={{ fontVariant: ["tabular-nums"] }}
                    >
                      {report.summary.cannot_check} cannot check
                    </Text>
                  </>
                )}
              </View>
            )}
          </View>

          {/* Rose banner for injection warning */}
          {report.injection_warning ? (
            <View className="bg-destructive-soft border border-destructive/20 rounded-xl p-3.5 gap-1.5">
              <View className="flex-row items-start gap-2">
                <Icon name="warning" size={16} color={colors.destructive} />
                <View className="flex-1 min-w-0 gap-1">
                  {injectionWarningText ? (
                    <Text className="text-xs font-semibold text-destructive">
                      {injectionWarningText}
                    </Text>
                  ) : null}
                  <Text className="text-xs text-destructive">
                    FreelanceGuard removed lines that looked like instructions
                    to the AI.
                  </Text>
                </View>
              </View>
            </View>
          ) : null}

          {/* Amber banner for review banner */}
          {report.review_banner ? (
            <View className="bg-warning-soft border border-warning/20 rounded-xl p-3.5 flex-row items-start gap-2">
              <Icon name="warning" size={16} color={colors.warning} />
              <Text className="text-xs font-semibold text-warning flex-1 min-w-0">
                {report.review_banner}
              </Text>
            </View>
          ) : null}

          {/* Notice when AI verdicts are unavailable */}
          {!report.ai_verdicts_available && (
            <View className="bg-warning-soft border border-warning/20 rounded-xl p-3.5 flex-row items-start gap-2">
              <Icon name="warning" size={16} color={colors.warning} />
              <Text className="text-xs font-semibold text-warning flex-1 min-w-0">
                The AI could not give verdicts this time. Please review the work
                yourself.
              </Text>
            </View>
          )}

          {/* Checklist items */}
          <View className="gap-3">
            {report.items.map((item, idx) => {
              const verdictStatus =
                item.verdict === "met"
                  ? "met"
                  : item.verdict === "not_met"
                  ? "not_met"
                  : item.verdict === "cannot_check"
                  ? "cannot_check"
                  : "no_verdict";

              const verdictLabel =
                item.verdict === "met"
                  ? "Met"
                  : item.verdict === "not_met"
                  ? "Not met"
                  : item.verdict === "cannot_check"
                  ? "Cannot check"
                  : "No verdict";

              return (
                <View
                  key={item.item}
                  className={cn(
                    "gap-2",
                    idx > 0 && "border-t border-border pt-3"
                  )}
                >
                  <View className="flex-row items-start justify-between gap-2">
                    <View className="flex-1 min-w-0 gap-0.5">
                      <Text className="text-xs font-semibold text-muted-foreground">
                        Criterion {item.item}
                      </Text>
                      <Text className="text-sm font-semibold text-foreground">
                        {item.done_when}
                      </Text>
                    </View>
                    <Badge status={verdictStatus} label={verdictLabel} />
                  </View>

                  {/* Reason */}
                  <Text className="text-sm text-foreground leading-relaxed">
                    {item.reason}
                  </Text>

                  {/* Evidence quotes */}
                  {item.evidence && item.evidence.length > 0 && (
                    <View className="gap-2">
                      {item.evidence.map((ev, evIdx) => (
                        <View
                          key={evIdx}
                          className="border-l-2 border-border pl-3 gap-0.5"
                        >
                          {ev.filename ? (
                            <Text className="text-xs font-mono font-semibold text-muted-foreground">
                              {ev.filename}
                            </Text>
                          ) : null}
                          <Text className="text-xs italic text-foreground">
                            "{ev.quote}"
                          </Text>
                        </View>
                      ))}
                    </View>
                  )}

                  {/* Needs review amber tag */}
                  {item.needs_review && (
                    <View className="self-start flex-row items-center gap-1.5 px-2.5 py-1 rounded-full bg-warning-soft">
                      <Icon name="warning" size={12} color={colors.warning} />
                      <Text className="text-xs font-semibold text-warning">
                        Needs human review
                      </Text>
                    </View>
                  )}
                </View>
              );
            })}
          </View>

          {/* Sources summary if present */}
          {report.sources && report.sources.length > 0 && (
            <View className="pt-3 border-t border-border flex-row flex-wrap items-center gap-1.5">
              <Text className="text-xs font-semibold text-muted-foreground">
                Sources:
              </Text>
              {report.sources.map((src, sIdx) => (
                <View
                  key={sIdx}
                  className={cn(
                    "px-2 py-0.5 rounded-md",
                    src.removed ? "bg-destructive-soft" : "bg-muted"
                  )}
                >
                  <Text
                    className={cn(
                      "text-xs font-mono",
                      src.removed ? "text-destructive" : "text-foreground"
                    )}
                  >
                    {src.filename}
                    {src.removed ? " (removed)" : ""}
                  </Text>
                </View>
              ))}
            </View>
          )}

          {/* Bottom disclaimer and bold notice */}
          <View className="pt-3 border-t border-border gap-1">
            <Text className="text-xs text-muted-foreground">
              {report.disclaimer ||
                "Advice only. The client decides whether to approve."}
            </Text>
            <Text className="text-xs font-semibold text-foreground">
              The AI advises. You decide.
            </Text>
          </View>
        </View>
      )}
    </View>
  );
}
