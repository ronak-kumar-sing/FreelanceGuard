import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { Badge, Button, ErrorBox, Muted } from "./ui";
import { api, ApiError } from "../lib/api";
import { formatDate } from "../lib/format";
import { useSession } from "../lib/session";
import {
  AiDocumentOut,
  BreachNoticeContent,
  MilestoneStatus,
  parseBreachNoticeContent,
} from "../lib/types";
import { colors } from "@/lib/theme";
import { Text } from "@/components/reusables/text";

interface BreachNoticeProps {
  dealId: string;
  milestoneId: string;
  milestoneStatus: MilestoneStatus;
  dueDate: string;
  userRole: "client" | "freelancer" | "viewer";
  isLocked: boolean;
  documents?: AiDocumentOut[] | null;
  onReloadDeal?: () => Promise<void> | void;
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

function findNewestBreachNotice(
  docs: AiDocumentOut[] | null | undefined,
  milestoneId: string
): AiDocumentOut | null {
  if (!docs || docs.length === 0) return null;
  const relevant = docs.filter(
    (d) => d.kind === "breach_notice" && d.milestone_id === milestoneId
  );
  if (relevant.length === 0) return null;
  relevant.sort(
    (a, b) =>
      new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
  );
  return relevant[0];
}

export function BreachNotice({
  dealId,
  milestoneId,
  milestoneStatus,
  dueDate,
  userRole,
  isLocked,
  documents,
  onReloadDeal,
}: BreachNoticeProps) {
  const { user } = useSession();

  const [doc, setDoc] = useState<AiDocumentOut | null>(() =>
    findNewestBreachNotice(documents, milestoneId)
  );
  const [drafting, setDrafting] = useState<boolean>(false);
  const [draftError, setDraftError] = useState<string | null>(null);

  const [confirmSend, setConfirmSend] = useState<boolean>(false);
  const [sending, setSending] = useState<boolean>(false);
  const [sendError, setSendError] = useState<string | null>(null);

  useEffect(() => {
    if (documents !== undefined) {
      setDoc(findNewestBreachNotice(documents, milestoneId));
    }
  }, [documents, milestoneId]);

  const loadDocuments = useCallback(async () => {
    if (!user || documents !== undefined) return;
    try {
      const res = await api<AiDocumentOut[]>(`/deals/${dealId}/documents`);
      setDoc(findNewestBreachNotice(res, milestoneId));
    } catch {
      // Ignore silent background load error when documents were not provided
    }
  }, [dealId, documents, milestoneId, user?.id]);

  useEffect(() => {
    if (documents === undefined) {
      void loadDocuments();
    }
  }, [documents, loadDocuments]);

  if (!user) {
    return null;
  }

  const todayStr = new Date().toISOString().slice(0, 10);
  const isOverdue =
    (milestoneStatus === "funded" || milestoneStatus === "revision") &&
    Boolean(dueDate) &&
    dueDate < todayStr;
  const canDraft =
    userRole === "client" &&
    isLocked &&
    (isOverdue || milestoneStatus === "ghosted");

  const visibleDoc =
    doc && (userRole === "client" || doc.status === "sent") ? doc : null;

  if (!canDraft && !visibleDoc) {
    return null;
  }

  const handleDraft = async () => {
    if (!canDraft || drafting) return;
    setDrafting(true);
    setDraftError(null);
    setConfirmSend(false);
    setSendError(null);

    try {
      const created = await api<AiDocumentOut>(
        `/deals/${dealId}/milestones/${milestoneId}/breach-notice`,
        {
          method: "POST",
        }
      );
      setDoc(created);
      if (onReloadDeal) {
        await onReloadDeal();
      }
    } catch (err: unknown) {
      setDraftError(getErrorMessage(err, "Failed to draft Breach Notice."));
    } finally {
      setDrafting(false);
    }
  };

  const handleSend = async () => {
    if (!visibleDoc || visibleDoc.status !== "draft" || sending) return;
    setSending(true);
    setSendError(null);

    try {
      const updated = await api<AiDocumentOut>(
        `/deals/${dealId}/documents/${visibleDoc.id}/send`,
        {
          method: "POST",
        }
      );
      setDoc(updated);
      setConfirmSend(false);
      if (onReloadDeal) {
        await onReloadDeal();
      }
    } catch (err: unknown) {
      setSendError(getErrorMessage(err, "Failed to send Breach Notice."));
    } finally {
      setSending(false);
    }
  };

  const content: BreachNoticeContent | null = visibleDoc
    ? parseBreachNoticeContent(visibleDoc.content)
    : null;

  return (
    <View className="bg-muted border border-border rounded-xl p-4 gap-3">
      <View className="flex-row items-center justify-between flex-wrap gap-2">
        <Text className="text-sm font-bold text-foreground">Breach Notice</Text>
        {visibleDoc ? <Badge status={visibleDoc.status} /> : null}
      </View>

      {canDraft && (
        <View className="items-start">
          <Button
            variant="secondary"
            onPress={() => {
              void handleDraft();
            }}
            loading={drafting}
            disabled={drafting || sending}
            title="Draft a Breach Notice (AI)"
          />
        </View>
      )}

      {drafting && (
        <View className="bg-accent border border-primary/20 rounded-xl p-3.5 flex-row items-center gap-3">
          <ActivityIndicator size="small" color={colors.primary} />
          <Text className="text-sm font-medium text-primary flex-1">
            The local AI is working. This can take up to a minute.
          </Text>
        </View>
      )}

      {draftError ? <ErrorBox message={draftError} /> : null}

      {visibleDoc && content && (
        <View className="bg-card border border-border rounded-xl p-3.5 gap-3">
          {content.subject ? (
            <Text className="text-sm font-bold text-foreground">
              {content.subject}
            </Text>
          ) : null}

          {content.paragraphs.length > 0 && (
            <View className="gap-2">
              {content.paragraphs.map((para, idx) => (
                <View key={idx} className="gap-1">
                  <Text className="text-xs text-foreground leading-relaxed">
                    {para.text}
                  </Text>
                  {para.refs.length > 0 && (
                    <View className="flex-row flex-wrap items-center gap-1">
                      {para.refs.map((ref, rIdx) => (
                        <View
                          key={`${ref}-${rIdx}`}
                          className="bg-accent border border-primary/20 rounded px-1.5 py-0.5"
                        >
                          <Text className="text-xs font-mono font-semibold text-primary">
                            {ref}
                          </Text>
                        </View>
                      ))}
                    </View>
                  )}
                </View>
              ))}
            </View>
          )}

          {content.facts && (
            <View className="bg-muted border border-border rounded-lg p-3 flex-row flex-wrap gap-4">
              <View>
                <Muted className="text-xs">Days overdue</Muted>
                <Text className="text-xs font-bold text-foreground mt-0.5">
                  {content.facts.days_overdue}
                </Text>
              </View>
              <View>
                <Muted className="text-xs">Due date</Muted>
                <Text className="text-xs font-bold text-foreground mt-0.5">
                  {formatDate(content.facts.due_date)}
                </Text>
              </View>
              <View>
                <Muted className="text-xs">Grace days</Muted>
                <Text className="text-xs font-bold text-foreground mt-0.5">
                  {content.facts.grace_days}
                </Text>
              </View>
            </View>
          )}

          {content.remedies.length > 0 && (
            <View className="gap-1.5">
              <Text className="text-xs font-bold uppercase tracking-wider text-foreground">
                Remedies
              </Text>
              <View className="gap-1">
                {content.remedies.map((remedy, idx) => (
                  <Text
                    key={idx}
                    className="text-xs text-foreground leading-relaxed"
                  >
                    • {remedy}
                  </Text>
                ))}
              </View>
            </View>
          )}

          {visibleDoc.status === "draft" && userRole === "client" && (
            <View className="pt-2 border-t border-border gap-2.5">
              {!confirmSend ? (
                <View className="items-start">
                  <Button
                    variant="primary"
                    onPress={() => {
                      setSendError(null);
                      setConfirmSend(true);
                    }}
                    disabled={drafting || sending}
                    title="Send to the freelancer"
                  />
                </View>
              ) : (
                <View className="bg-warning-soft border border-warning/20 rounded-xl p-3 gap-2.5">
                  <Text className="text-xs font-medium text-warning">
                    Send this Breach Notice to the freelancer? This records the
                    notice in the event log.
                  </Text>
                  <View className="flex-row flex-wrap items-center gap-2">
                    <Button
                      variant="secondary"
                      onPress={() => setConfirmSend(false)}
                      disabled={sending}
                      title="Cancel"
                      className="py-1.5 px-3"
                    />
                    <Button
                      variant="primary"
                      onPress={() => {
                        void handleSend();
                      }}
                      loading={sending}
                      disabled={sending}
                      title="Confirm"
                      className="py-1.5 px-3"
                    />
                  </View>
                </View>
              )}

              {sendError ? <ErrorBox message={sendError} /> : null}
            </View>
          )}

          {visibleDoc.status === "sent" && (
            <View className="pt-2 border-t border-border">
              <Text className="text-xs font-semibold text-success">
                Sent {formatDate(visibleDoc.sent_at ?? visibleDoc.created_at)}
              </Text>
            </View>
          )}
        </View>
      )}

      <Muted className="text-xs">
        The AI drafts the notice from the contract's clause 6. You decide
        whether to send it.
      </Muted>
    </View>
  );
}
