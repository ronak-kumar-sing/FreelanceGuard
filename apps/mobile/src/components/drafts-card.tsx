import React, { useCallback, useEffect, useState } from "react";
import { Text, View } from "react-native";
import { Button, Card, ErrorBox, H2, Muted } from "./ui";
import { api, ApiError } from "../lib/api";
import {
  AgentDraftOut,
  AiDocumentOut,
  DraftKind,
  DraftSource,
} from "../lib/types";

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
        const res = await api<AgentDraftOut[]>(`/deals/${dealId}/drafts`, {
          userId,
        });
        setInternalDrafts(res);
      } catch {
        setInternalDrafts([]);
      }
    }
    if (initialDocuments === undefined) {
      try {
        const docsRes = await api<AiDocumentOut[]>(
          `/deals/${dealId}/documents`,
          { userId }
        );
        setInternalDocs(docsRes);
      } catch {
        setInternalDocs([]);
      }
    }
  }, [dealId, initialDrafts, initialDocuments, userId]);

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
        userId,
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
        userId,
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
    <Card className="mb-4">
      <H2 className="mb-1">Waiting for your approval</H2>
      <Muted className="mb-4">
        The AI only drafts. Nothing is sent until you approve.
      </Muted>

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

          return (
            <View
              key={draft.id}
              className="p-4 bg-slate-50 border border-slate-200 rounded-xl gap-3"
            >
              {/* Kind & source labels */}
              <View className="flex-row items-center justify-between flex-wrap gap-2">
                <Text className="text-sm font-bold text-slate-900">
                  {getDraftKindLabel(draft.kind)}
                </Text>
                <View className="bg-indigo-50 border border-indigo-200 px-2.5 py-0.5 rounded-full">
                  <Text className="text-xs font-semibold text-indigo-700">
                    {getDraftSourceLabel(draft.source)}
                  </Text>
                </View>
              </View>

              {/* Content preview */}
              {isHandover && handoverData ? (
                <View className="bg-white border border-slate-200 rounded-lg p-3 gap-2">
                  {handoverData.summaryLines.length > 0 && (
                    <View className="gap-1 mb-1">
                      <Text className="text-xs font-bold text-slate-800">
                        Summary:
                      </Text>
                      {handoverData.summaryLines.map((line, idx) => (
                        <Text
                          key={idx}
                          className="text-xs text-slate-700 leading-relaxed"
                        >
                          • {line}
                        </Text>
                      ))}
                    </View>
                  )}
                  <Text className="text-xs font-medium text-slate-700">
                    Shared files: {handoverData.sharedFilesCount}{" "}
                    {handoverData.sharedFilesCount === 1 ? "file" : "files"}
                  </Text>
                  <Text className="text-xs text-slate-500 italic">
                    Only work from paid milestones is shared (contract clause
                    7).
                  </Text>
                </View>
              ) : (
                <View className="bg-white border border-slate-200 rounded-lg p-3">
                  <Text className="text-xs text-slate-800 leading-relaxed">
                    {otherText}
                  </Text>
                </View>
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
