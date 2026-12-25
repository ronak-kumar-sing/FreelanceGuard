import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { Button, ErrorBox, Muted } from "./ui";
import { api, ApiError } from "../lib/api";
import { formatDate } from "../lib/format";
import { useSession } from "../lib/session";
import {
  Action,
  AiDocumentOut,
  CitedLine,
  DealDetailOut,
  EvidencePackContent,
  EvidencePackIn,
  parseEvidencePackContent,
} from "../lib/types";
import { colors } from "@/lib/theme";
import { Text } from "@/components/reusables/text";

interface DisputePanelProps {
  dealId: string;
  milestoneId: string;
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

function CitedLineItem({ line }: { line: CitedLine }) {
  return (
    <View className="bg-card border border-border rounded-lg p-2.5 gap-1.5">
      <Text className="text-xs text-foreground leading-relaxed">
        {line.text}
      </Text>
      {line.refs.length > 0 && (
        <View className="flex-row flex-wrap items-center gap-1">
          {line.refs.map((ref, rIdx) => (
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
  );
}

export function DisputePanel({
  dealId,
  milestoneId,
  onReloadDeal,
}: DisputePanelProps) {
  const { user } = useSession();
  const [loading, setLoading] = useState<boolean>(true);
  const [building, setBuilding] = useState<boolean>(false);
  const [packDoc, setPackDoc] = useState<AiDocumentOut | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [pendingDecision, setPendingDecision] = useState<
    "resolve_pay" | "resolve_refund" | null
  >(null);
  const [resolving, setResolving] = useState<Action | null>(null);
  const [resolveError, setResolveError] = useState<string | null>(null);

  const loadEvidencePack = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);
    try {
      const docsRes = await api<AiDocumentOut[]>(`/deals/${dealId}/documents`);
      const relevant = (docsRes || []).filter(
        (d) => d.kind === "evidence_pack" && d.milestone_id === milestoneId
      );
      relevant.sort(
        (a, b) =>
          new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
      );
      setPackDoc(relevant[0] ?? null);
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to load evidence pack."));
    } finally {
      setLoading(false);
    }
  }, [dealId, milestoneId, user?.id]);

  useEffect(() => {
    void loadEvidencePack();
  }, [loadEvidencePack]);

  if (!user) {
    return null;
  }

  const isAdmin = user.isAdmin || user.roleLabel === "Admin";

  const handleBuildEvidencePack = async () => {
    if (building) return;
    setBuilding(true);
    setError(null);

    const payload: EvidencePackIn = { milestone_id: milestoneId };
    try {
      const created = await api<AiDocumentOut>(
        `/deals/${dealId}/evidence-pack`,
        {
          method: "POST",
          json: payload,
        }
      );
      setPackDoc(created);
      if (onReloadDeal) {
        await onReloadDeal();
      }
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to build the Evidence Pack."));
    } finally {
      setBuilding(false);
    }
  };

  const handleResolve = async (action: "resolve_pay" | "resolve_refund") => {
    if (resolving) return;
    setResolving(action);
    setResolveError(null);

    try {
      await api<DealDetailOut>(
        `/deals/${dealId}/milestones/${milestoneId}/actions`,
        {
          method: "POST",
          json: { action },
        }
      );
      setPendingDecision(null);
      if (onReloadDeal) {
        await onReloadDeal();
      }
    } catch (err: unknown) {
      setResolveError(getErrorMessage(err, "Failed to resolve dispute."));
    } finally {
      setResolving(null);
    }
  };

  const content: EvidencePackContent | null = packDoc
    ? parseEvidencePackContent(packDoc.content)
    : null;

  return (
    <View className="bg-muted border border-border rounded-xl p-4 gap-4">
      {/* Evidence Pack section */}
      <View className="gap-3">
        <View className="flex-row items-center justify-between flex-wrap gap-2">
          <Text className="text-sm font-bold text-foreground">
            Evidence Pack
          </Text>
          {packDoc?.created_at ? (
            <Text className="text-xs text-muted-foreground">
              {formatDate(packDoc.created_at)}
            </Text>
          ) : null}
        </View>

        <Muted className="text-xs">
          Every line cites the event log or a delivered file.
        </Muted>

        <View className="items-start">
          <Button
            variant="primary"
            onPress={() => {
              void handleBuildEvidencePack();
            }}
            loading={building}
            disabled={building || resolving !== null}
            title="Build the Evidence Pack (AI)"
          />
        </View>

        {building && (
          <View className="bg-accent border border-primary/20 rounded-xl p-3.5 flex-row items-center gap-3">
            <ActivityIndicator size="small" color={colors.primary} />
            <Text className="text-sm font-medium text-primary flex-1">
              The local AI is working. This can take up to a minute.
            </Text>
          </View>
        )}

        {error ? <ErrorBox message={error} /> : null}

        {loading && !packDoc ? (
          <View className="py-3 items-center justify-center">
            <ActivityIndicator size="small" color={colors.primary} />
            <Muted className="text-xs mt-1">Loading evidence pack...</Muted>
          </View>
        ) : content ? (
          <View className="gap-3 pt-2 border-t border-border">
            {content.droppedCount > 0 && (
              <View className="bg-warning-soft border border-warning/20 rounded-lg p-3">
                <Text className="text-xs font-medium text-warning">
                  Lines without a valid citation were removed
                </Text>
              </View>
            )}

            {content.summary.length > 0 && (
              <View className="gap-2">
                <Text className="text-xs font-bold uppercase tracking-wider text-foreground">
                  Summary
                </Text>
                <View className="gap-2">
                  {content.summary.map((line, idx) => (
                    <CitedLineItem key={idx} line={line} />
                  ))}
                </View>
              </View>
            )}

            {content.timeline.length > 0 && (
              <View className="gap-2">
                <Text className="text-xs font-bold uppercase tracking-wider text-foreground">
                  Timeline
                </Text>
                <View className="gap-2">
                  {content.timeline.map((line, idx) => (
                    <CitedLineItem key={idx} line={line} />
                  ))}
                </View>
              </View>
            )}

            {content.open_questions.length > 0 && (
              <View className="gap-1.5">
                <Text className="text-xs font-bold uppercase tracking-wider text-foreground">
                  Open questions
                </Text>
                <View className="bg-card border border-border rounded-lg p-3 gap-1">
                  {content.open_questions.map((question, idx) => (
                    <Text
                      key={idx}
                      className="text-xs text-foreground leading-relaxed"
                    >
                      • {question}
                    </Text>
                  ))}
                </View>
              </View>
            )}
          </View>
        ) : null}
      </View>

      {/* Admin decision section */}
      <View className="pt-3 border-t border-border gap-3">
        <Text className="text-sm font-bold text-foreground">Admin decision</Text>

        {isAdmin ? (
          <View className="gap-3">
            <View className="flex-row flex-wrap items-center gap-2">
              <Button
                variant="primary"
                onPress={() => {
                  setResolveError(null);
                  setPendingDecision("resolve_pay");
                }}
                disabled={resolving !== null || building}
                title="Pay the freelancer"
              />
              <Button
                variant="danger"
                onPress={() => {
                  setResolveError(null);
                  setPendingDecision("resolve_refund");
                }}
                disabled={resolving !== null || building}
                title="Refund the client"
              />
            </View>

            {pendingDecision !== null && (
              <View className="bg-destructive-soft border border-destructive/20 rounded-xl p-3 gap-2.5">
                <Text className="text-xs font-bold text-destructive">
                  {pendingDecision === "resolve_pay"
                    ? "Pay the freelancer"
                    : "Refund the client"}
                </Text>
                <Text className="text-xs font-medium text-destructive">
                  This moves the escrow and cannot be undone.
                </Text>
                <View className="flex-row flex-wrap items-center gap-2">
                  <Button
                    variant="secondary"
                    onPress={() => setPendingDecision(null)}
                    disabled={resolving !== null}
                    title="Cancel"
                    className="py-1.5 px-3"
                  />
                  <Button
                    variant={
                      pendingDecision === "resolve_pay" ? "primary" : "danger"
                    }
                    onPress={() => {
                      void handleResolve(pendingDecision);
                    }}
                    loading={resolving === pendingDecision}
                    disabled={resolving !== null}
                    title="Confirm"
                    className="py-1.5 px-3"
                  />
                </View>
              </View>
            )}

            {resolveError ? <ErrorBox message={resolveError} /> : null}
          </View>
        ) : (
          <Muted className="text-xs">Waiting for an admin to decide.</Muted>
        )}
      </View>
    </View>
  );
}
