import React, { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { Button, Card, ErrorBox, Muted } from "./ui";
import { Icon } from "./icon";
import { api, ApiError } from "../lib/api";
import {
  AgentDraftOut,
  AiDocumentOut,
  DraftKind,
  DraftSource,
} from "../lib/types";
import { colors } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { Text } from "@/components/reusables/text";

interface DraftsCardProps {
  dealId: string;
  userId: string;
  drafts?: AgentDraftOut[] | null;
  documents?: AiDocumentOut[] | null;
  onDecided: () => Promise<void> | void;
}

interface HandoverPreviewData {
  summaryLines: string[];
  sharedFilesCount: number;
}

function extractHandoverPreview(
  content: unknown,
  documents?: AiDocumentOut[] | null
): HandoverPreviewData {
  let targetObj: Record<string, unknown> | null = null;

  if (content && typeof content === "object") {
    const raw = content as Record<string, unknown>;
    if ("summary" in raw || "files_shared" in raw) {
      targetObj = raw;
    } else if (typeof raw.document_id === "string" && documents) {
      const matched = documents.find((doc) => doc.id === raw.document_id);
      if (matched && matched.content && typeof matched.content === "object") {
        targetObj = matched.content as Record<string, unknown>;
      }
    }
  }

  if (!targetObj && documents) {
    const handoverDoc = documents.find((d) => d.kind === "handover_pack");
    if (
      handoverDoc &&
      handoverDoc.content &&
      typeof handoverDoc.content === "object"
    ) {
      targetObj = handoverDoc.content as Record<string, unknown>;
    }
  }

  const summaryLines: string[] = [];
  let sharedFilesCount = 0;

  if (targetObj) {
    if (Array.isArray(targetObj.summary)) {
      for (const item of targetObj.summary) {
        if (typeof item === "string" && item.trim()) {
          summaryLines.push(item.trim());
        } else if (item && typeof item === "object") {
          const itemObj = item as Record<string, unknown>;
          if (typeof itemObj.text === "string" && itemObj.text.trim()) {
            summaryLines.push(itemObj.text.trim());
          }
        }
        if (summaryLines.length >= 6) {
          break;
        }
      }
    }

    if (Array.isArray(targetObj.files_shared)) {
      sharedFilesCount = targetObj.files_shared.length;
    } else if (typeof targetObj.files_shared === "number") {
      sharedFilesCount = targetObj.files_shared;
    } else if (typeof targetObj.files_count === "number") {
      sharedFilesCount = targetObj.files_count;
    }
  }

  return {
    summaryLines: summaryLines.slice(0, 6),
    sharedFilesCount,
  };
}

function extractOtherDraftPreview(content: unknown): string {
  if (content && typeof content === "object") {
    const obj = content as Record<string, unknown>;
    if (typeof obj.text === "string") {
      return obj.text;
    }
    if (typeof obj.message === "string") {
      return obj.message;
    }
  }
  try {
    const json = JSON.stringify(content) ?? "";
    return json.slice(0, 300);
  } catch {
    return "";
  }
}

function getDraftKindLabel(kind: DraftKind | string): string {
  switch (kind) {
    case "handover_pack":
      return "Handover Pack for the new freelancer";
    case "reminder":
      return "Reminder";
    case "change_request":
      return "Change request";
    default:
      return kind.replace(/_/g, " ");
  }
}

function getDraftSourceLabel(source: DraftSource | string): string {
  if (source === "agent") {
    return "Drafted by AI";
  }
  return "Drafted by code";
}

export function DraftsCard({
  dealId,
  userId,
  drafts: initialDrafts,
  documents: initialDocuments,
  onDecided,
}: DraftsCardProps) {
  const [internalDrafts, setInternalDrafts] = useState<AgentDraftOut[] | null>(
    initialDrafts ?? null
  );
  const [internalDocs, setInternalDocs] = useState<AiDocumentOut[] | null>(
    initialDocuments ?? null
  );
  const [actingDraftId, setActingDraftId] = useState<string | null>(null);
  const [actingAction, setActingAction] = useState<
    "approve" | "reject" | null
  >(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    if (initialDrafts !== undefined) {
      setInternalDrafts(initialDrafts);
    }
  }, [initialDrafts]);

  useEffect(() => {
    if (initialDocuments !== undefined) {
      setInternalDocs(initialDocuments);
    }
  }, [initialDocuments]);

  const loadMissingData = useCallback(async () => {
    if (initialDrafts === undefined) {
      try {
        const res = await api<AgentDraftOut[]>(`/deals/${dealId}/drafts`);
        setInternalDrafts(res);
      } catch {
        setInternalDrafts([]);
      }
    }
    if (initialDocuments === undefined) {
      try {
        const docsRes = await api<AiDocumentOut[]>(
          `/deals/${dealId}/documents`
        );
        setInternalDocs(docsRes);
      } catch {
        setInternalDocs([]);
      }
    }
  }, [dealId, initialDrafts, initialDocuments]);

  useEffect(() => {
    if (initialDrafts === undefined || initialDocuments === undefined) {
      loadMissingData();
    }
  }, [initialDrafts, initialDocuments, loadMissingData]);

  const effectiveDrafts =
    initialDrafts !== undefined ? initialDrafts : internalDrafts;
  const effectiveDocs =
    initialDocuments !== undefined ? initialDocuments : internalDocs;

  const pendingDrafts = (effectiveDrafts ?? []).filter(
    (draft) => draft.status === "pending" && draft.for_user_id === userId
  );

  if (pendingDrafts.length === 0) {
    return null;
  }

  const handleApprove = async (draftId: string) => {
    if (actingDraftId) return;
    setActingDraftId(draftId);
    setActingAction("approve");
    setErrors((prev) => ({ ...prev, [draftId]: "" }));

    try {
      await api<AgentDraftOut>(`/deals/${dealId}/drafts/${draftId}/approve`, {
        method: "POST",
        json: null,
      });
      await onDecided();
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setErrors((prev) => ({ ...prev, [draftId]: err.message }));
      } else if (err instanceof Error) {
        setErrors((prev) => ({ ...prev, [draftId]: err.message }));
      } else {
        setErrors((prev) => ({
          ...prev,
          [draftId]: "Failed to approve draft.",
        }));
      }
    } finally {
      setActingDraftId(null);
      setActingAction(null);
    }
  };

  const handleReject = async (draftId: string) => {
    if (actingDraftId) return;
    setActingDraftId(draftId);
    setActingAction("reject");
    setErrors((prev) => ({ ...prev, [draftId]: "" }));

    try {
      await api<AgentDraftOut>(`/deals/${dealId}/drafts/${draftId}/reject`, {
        method: "POST",
        json: null,
      });
      await onDecided();
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setErrors((prev) => ({ ...prev, [draftId]: err.message }));
      } else if (err instanceof Error) {
        setErrors((prev) => ({ ...prev, [draftId]: err.message }));
      } else {
        setErrors((prev) => ({
          ...prev,
          [draftId]: "Failed to reject draft.",
        }));
      }
    } finally {
      setActingDraftId(null);
      setActingAction(null);
    }
  };

  return (
    <Card className="mb-4 gap-4">
      <View className="gap-1">
        <View className="flex-row items-center gap-2">
          <Icon name="ai" size={18} color={colors.primary} />
          <Text className="text-base font-semibold text-foreground">
            Waiting for your approval
          </Text>
        </View>
        <Muted>The AI only drafts. Nothing is sent until you approve.</Muted>
      </View>

      <View className="gap-4">
        {pendingDrafts.map((draft) => {
          const isHandover = draft.kind === "handover_pack";
          const handoverData = isHandover
            ? extractHandoverPreview(draft.content, effectiveDocs)
            : null;
          const otherText = !isHandover
            ? extractOtherDraftPreview(draft.content)
            : "";
          const draftError = errors[draft.id];
          const isActingThisDraft = actingDraftId === draft.id;
          const isAiSource = draft.source === "agent";

          return (
            <View
              key={draft.id}
              className="border-t border-border pt-4 gap-3"
            >
              {/* Kind & source labels */}
              <View className="flex-row items-center justify-between flex-wrap gap-2">
                <Text className="text-sm font-semibold text-foreground flex-1 min-w-0">
                  {getDraftKindLabel(draft.kind)}
                </Text>
                <View
                  className={cn(
                    "flex-row items-center gap-1 px-2.5 py-1 rounded-full",
                    isAiSource ? "bg-accent" : "bg-muted"
                  )}
                >
                  {isAiSource ? (
                    <Icon name="ai" size={12} color={colors.primary} />
                  ) : null}
                  <Text
                    className={cn(
                      "text-xs font-semibold",
                      isAiSource ? "text-primary" : "text-muted-foreground"
                    )}
                  >
                    {getDraftSourceLabel(draft.source)}
                  </Text>
                </View>
              </View>

              {/* Content preview */}
              {isHandover && handoverData ? (
                <View className="gap-2">
                  {handoverData.summaryLines.length > 0 && (
                    <View className="gap-1.5">
                      <Text className="text-xs font-semibold text-muted-foreground">
                        Summary:
                      </Text>
                      {handoverData.summaryLines.map((line, idx) => (
                        <View key={idx} className="flex-row items-start gap-2">
                          <View className="w-1.5 h-1.5 rounded-full bg-muted-foreground mt-2 shrink-0" />
                          <Text className="text-sm text-foreground leading-relaxed flex-1 min-w-0">
                            {line}
                          </Text>
                        </View>
                      ))}
                    </View>
                  )}
                  <Text className="text-xs font-medium text-foreground">
                    Shared files: {handoverData.sharedFilesCount}{" "}
                    {handoverData.sharedFilesCount === 1 ? "file" : "files"}
                  </Text>
                  <Text className="text-xs text-muted-foreground italic">
                    Only work from paid milestones is shared (contract clause
                    7).
                  </Text>
                </View>
              ) : (
                <Text className="text-sm text-foreground leading-relaxed">
                  {otherText}
                </Text>
              )}

              {/* Action buttons */}
              <View className="flex-row items-center gap-2 pt-1 flex-wrap">
                <Button
                  variant="primary"
                  onPress={() => handleApprove(draft.id)}
                  loading={isActingThisDraft && actingAction === "approve"}
                  disabled={actingDraftId !== null}
                  title="Approve and share"
                />
                <Button
                  variant="secondary"
                  onPress={() => handleReject(draft.id)}
                  loading={isActingThisDraft && actingAction === "reject"}
                  disabled={actingDraftId !== null}
                  title="Reject"
                />
              </View>

              {draftError ? <ErrorBox message={draftError} /> : null}
            </View>
          );
        })}
      </View>
    </Card>
  );
}
