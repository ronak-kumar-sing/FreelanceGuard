import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { Badge, Button, ErrorBox, Muted } from "./ui";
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
        <View className="bg-muted border border-border rounded-lg p-3">
          <View className="flex-row items-center justify-between mb-1.5 flex-wrap gap-1">
            <Text className="text-xs font-bold uppercase tracking-wider text-foreground">
              Latest delivery · Round {latestSub.round}
            </Text>
            <Text className="text-xs text-muted-foreground">
              {formatDate(latestSub.created_at)}
            </Text>
          </View>

          {latestSub.note ? (
            <Text className="text-sm text-foreground mb-2">
              <Text className="text-xs font-semibold text-foreground">Note: </Text>
              {latestSub.note}
            </Text>
          ) : (
            <Text className="text-xs text-muted-foreground italic mb-2">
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
                  className="bg-card border border-border rounded px-2 py-0.5"
                >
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
          <Text className="text-sm font-medium text-primary flex-1">
            The local AI is checking the work against the contract. This can take
            1–2 minutes.
          </Text>
        </View>
      )}

      {error ? <ErrorBox message={error} /> : null}

      {/* Report view */}
      {report && (
        <View className="bg-card border border-border rounded-xl p-4 gap-3 mt-1 shadow-sm">
          <View className="flex-row items-center justify-between pb-2 border-b border-border flex-wrap gap-2">
            <Text className="text-sm font-bold text-foreground">
              AI Submission Check
            </Text>
            {report.summary && (
              <View className="flex-row items-center gap-2">
                <Text className="text-xs text-success font-semibold">
                  {report.summary.met} met
                </Text>
                <Text className="text-xs text-muted-foreground">·</Text>
                <Text className="text-xs text-destructive font-semibold">
                  {report.summary.not_met} not met
                </Text>
                {report.summary.cannot_check > 0 && (
                  <>
                    <Text className="text-xs text-muted-foreground">·</Text>
                    <Text className="text-xs text-warning font-semibold">
                      {report.summary.cannot_check} cannot check
                    </Text>
                  </>
                )}
              </View>
            )}
          </View>

          {/* Rose banner for injection warning */}
          {report.injection_warning ? (
            <View className="bg-destructive-soft border border-destructive/20 rounded-xl p-3.5">
              {injectionWarningText ? (
                <Text className="text-xs font-semibold text-destructive mb-1">
                  {injectionWarningText}
                </Text>
              ) : null}
              <Text className="text-xs text-destructive">
                FreelanceGuard removed lines that looked like instructions to the AI.
              </Text>
            </View>
          ) : null}

          {/* Amber banner for review banner */}
          {report.review_banner ? (
            <View className="bg-warning-soft border border-warning/20 rounded-xl p-3.5">
              <Text className="text-xs font-semibold text-warning">
                {report.review_banner}
              </Text>
            </View>
          ) : null}

          {/* Notice when AI verdicts are unavailable */}
          {!report.ai_verdicts_available && (
            <View className="bg-warning-soft border border-warning/20 rounded-xl p-3.5">
              <Text className="text-xs font-semibold text-warning">
                The AI could not give verdicts this time. Please review the work
                yourself.
              </Text>
            </View>
          )}

          {/* Checklist items */}
          <View className="gap-3">
            {report.items.map((item) => {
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
                  className="bg-muted border border-border rounded-lg p-3.5"
                >
                  <View className="flex-row items-start justify-between gap-2 mb-2">
                    <View className="flex-1">
                      <Text className="text-xs font-bold uppercase tracking-wider text-muted-foreground mb-0.5">
                        Criterion {item.item}
                      </Text>
                      <Text className="text-sm font-semibold text-foreground">
                        {item.done_when}
                      </Text>
                    </View>
                    <Badge status={verdictStatus} label={verdictLabel} />
                  </View>

                  {/* Reason */}
                  <Text className="text-xs text-foreground mb-2">
                    {item.reason}
                  </Text>

                  {/* Evidence quotes */}
                  {item.evidence && item.evidence.length > 0 && (
                    <View className="gap-1.5 mt-1">
                      {item.evidence.map((ev, evIdx) => (
                        <View
                          key={evIdx}
                          className="bg-accent border border-border rounded-md p-2.5"
                        >
                          {ev.filename ? (
                            <Text className="text-xs font-mono font-semibold text-muted-foreground mb-0.5">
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
                    <View className="self-start mt-2 px-2.5 py-0.5 rounded-full bg-warning-soft border border-warning/20">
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
            <View className="pt-2 border-t border-border flex-row flex-wrap items-center gap-1.5">
              <Text className="text-xs font-semibold text-muted-foreground">
                Sources:
              </Text>
              {report.sources.map((src, sIdx) => (
                <View
                  key={sIdx}
                  className={`px-2 py-0.5 rounded border ${
                    src.removed
                      ? "bg-destructive-soft border-destructive/20"
                      : "bg-muted border-border"
                  }`}
                >
                  <Text
                    className={`text-xs font-mono ${
                      src.removed ? "text-destructive" : "text-foreground"
                    }`}
                  >
                    {src.filename}
                    {src.removed ? " (removed)" : ""}
                  </Text>
                </View>
              ))}
            </View>
          )}

          {/* Bottom disclaimer and bold notice */}
          <View className="pt-3 border-t border-border">
            <Text className="text-xs text-muted-foreground">
              {report.disclaimer ||
                "Advice only. The client decides whether to approve."}
            </Text>
            <Text className="text-xs font-bold text-foreground mt-1">
              The AI advises. You decide.
            </Text>
          </View>
        </View>
      )}
    </View>
  );
}
