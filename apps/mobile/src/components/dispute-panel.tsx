import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { Button, ErrorBox, Muted } from "./ui";
import { Icon } from "./icon";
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
    <View className="border-l-2 border-border pl-3 gap-1.5">
      <Text className="text-sm text-foreground leading-relaxed">
        {line.text}
      </Text>
      {line.refs.length > 0 && (
        <View className="flex-row flex-wrap items-center gap-1.5">
          {line.refs.map((ref, rIdx) => (
            <View
              key={`${ref}-${rIdx}`}
              className="bg-accent border border-primary/20 rounded-md px-1.5 py-0.5"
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
    <View className="gap-4">
      {/* Evidence Pack section */}
      <View className="gap-3">
        <View className="flex-row items-center justify-between flex-wrap gap-2">
          <View className="flex-row items-center gap-1.5 flex-1 min-w-0">
            <Icon name="ai" size={16} color={colors.primary} />
            <Text className="text-base font-semibold text-foreground">
              Evidence Pack
            </Text>
          </View>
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
            variant={isAdmin ? "secondary" : "primary"}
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
            <Text className="text-sm font-medium text-primary flex-1 min-w-0">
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
          <View className="gap-3 pt-3 border-t border-border">
            {content.droppedCount > 0 && (
              <View className="bg-warning-soft border border-warning/20 rounded-xl p-3 flex-row items-start gap-2">
                <Icon name="warning" size={16} color={colors.warning} />
                <Text className="text-xs font-medium text-warning flex-1 min-w-0">
                  Lines without a valid citation were removed
                </Text>
              </View>
            )}

            {content.summary.length > 0 && (
              <View className="gap-2">
                <Text className="text-xs font-semibold text-muted-foreground">
                  Summary
                </Text>
                <View className="gap-2.5">
                  {content.summary.map((line, idx) => (
                    <CitedLineItem key={idx} line={line} />
                  ))}
                </View>
              </View>
            )}

            {content.timeline.length > 0 && (
              <View className="gap-2 border-t border-border pt-3">
                <Text className="text-xs font-semibold text-muted-foreground">
                  Timeline
                </Text>
                <View className="gap-2.5">
                  {content.timeline.map((line, idx) => (
                    <CitedLineItem key={idx} line={line} />
                  ))}
                </View>
              </View>
            )}

            {content.open_questions.length > 0 && (
              <View className="gap-1.5 border-t border-border pt-3">
                <Text className="text-xs font-semibold text-muted-foreground">
                  Open questions
                </Text>
                <View className="gap-1.5">
                  {content.open_questions.map((question, idx) => (
                    <View key={idx} className="flex-row items-start gap-2">
                      <View className="w-1.5 h-1.5 rounded-full bg-muted-foreground mt-2 shrink-0" />
                      <Text className="text-sm text-foreground leading-relaxed flex-1 min-w-0">
                        {question}
                      </Text>
                    </View>
                  ))}
                </View>
              </View>
            )}
          </View>
        ) : null}
      </View>

      {/* Admin decision section */}
      <View className="pt-3 border-t border-border gap-3">
        <Text className="text-base font-semibold text-foreground">
          Admin decision
        </Text>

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
                variant="secondary"
                onPress={() => {
                  setResolveError(null);
                  setPendingDecision("resolve_refund");
                }}
                disabled={resolving !== null || building}
                title="Refund the client"
              />
            </View>

            {pendingDecision !== null && (
              <View className="bg-destructive-soft border border-destructive/20 rounded-xl p-3.5 gap-2.5">
                <View className="flex-row items-center gap-2">
                  <Icon name="warning" size={16} color={colors.destructive} />
                  <Text className="text-xs font-semibold text-destructive">
                    {pendingDecision === "resolve_pay"
                      ? "Pay the freelancer"
                      : "Refund the client"}
                  </Text>
                </View>
                <Text className="text-xs font-medium text-destructive">
                  This moves the escrow and cannot be undone.
                </Text>
                <View className="flex-row flex-wrap items-center gap-2">
                  <Button
                    variant="secondary"
                    size="sm"
                    onPress={() => setPendingDecision(null)}
                    disabled={resolving !== null}
                    title="Cancel"
                  />
                  <Button
                    variant={
                      pendingDecision === "resolve_pay" ? "primary" : "danger"
                    }
                    size="sm"
                    onPress={() => {
                      void handleResolve(pendingDecision);
                    }}
                    loading={resolving === pendingDecision}
                    disabled={resolving !== null}
                    title="Confirm"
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
