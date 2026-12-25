import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { Button, Card, ErrorBox, Muted } from "./ui";
import { Icon } from "./icon";
import { api, ApiError } from "../lib/api";
import { formatDate } from "../lib/format";
import { useSession } from "../lib/session";
import {
  AiDocumentOut,
  parseRulebookCheckContent,
  RulebookCheckContent,
  RulebookCheckItem,
} from "../lib/types";
import { colors } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { Text } from "@/components/reusables/text";

interface RulebookCheckProps {
  dealId: string;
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

function RuleCheckStatusBadge({ status }: { status: string }) {
  const norm = status.toLowerCase();
  let bg = "bg-muted";
  let textColor = "text-muted-foreground";

  if (norm === "pass") {
    bg = "bg-success-soft";
    textColor = "text-success";
  } else if (norm === "warn" || norm === "warning") {
    bg = "bg-warning-soft";
    textColor = "text-warning";
  } else if (norm === "fail" || norm === "missing") {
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

function getUniqueBindingJa(check: RulebookCheckItem): string[] {
  const seen = new Set<string>();
  const result: string[] = [];

  if (check.binding_ja && check.binding_ja.trim()) {
    const trimmed = check.binding_ja.trim();
    seen.add(trimmed);
    result.push(trimmed);
  }

  for (const cit of check.citations) {
    if (cit.binding_ja && cit.binding_ja.trim()) {
      const trimmed = cit.binding_ja.trim();
      if (!seen.has(trimmed)) {
        seen.add(trimmed);
        result.push(trimmed);
      }
    }
  }

  return result;
}

export function RulebookCheck({ dealId }: RulebookCheckProps) {
  const { user } = useSession();

  const [doc, setDoc] = useState<AiDocumentOut | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [running, setRunning] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadExistingCheck = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);

    try {
      const docs = await api<AiDocumentOut[]>(`/deals/${dealId}/documents`);
      const rulebookDocs = (docs || []).filter(
        (d) => d.kind === "rulebook_check"
      );
      rulebookDocs.sort(
        (a, b) =>
          new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
      );
      setDoc(rulebookDocs[0] ?? null);
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to load rulebook check."));
    } finally {
      setLoading(false);
    }
  }, [dealId, user?.id]);

  useEffect(() => {
    void loadExistingCheck();
  }, [loadExistingCheck]);

  if (!user) {
    return null;
  }

  const handleRunCheck = async () => {
    if (running) return;
    setRunning(true);
    setError(null);

    try {
      const created = await api<AiDocumentOut>(
        `/deals/${dealId}/rulebook-check`,
        {
          method: "POST",
        }
      );
      setDoc(created);
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to run rulebook check."));
    } finally {
      setRunning(false);
    }
  };

  const content: RulebookCheckContent | null = doc
    ? parseRulebookCheckContent(doc.content)
    : null;

  return (
    <Card className="gap-4">
      <View className="gap-1">
        <View className="flex-row items-center gap-2">
          <Icon name="ai" size={18} color={colors.primary} />
          <Text className="text-base font-semibold text-foreground">
            Rulebook Check
          </Text>
        </View>
        <Muted>Rules are checked by code; the AI only explains them.</Muted>
      </View>

      <View className="items-start">
        <Button
          variant="secondary"
          onPress={() => {
            void handleRunCheck();
          }}
          loading={running}
          disabled={running}
          title="Check the contract against the law"
        />
      </View>

      {running && (
        <View className="bg-accent border border-primary/20 rounded-xl p-3.5 flex-row items-center gap-3">
          <ActivityIndicator size="small" color={colors.primary} />
          <Text className="text-sm font-medium text-primary flex-1 min-w-0">
            The local AI is working. This can take up to a minute.
          </Text>
        </View>
      )}

      {error ? <ErrorBox message={error} /> : null}

      {loading && !doc ? (
        <View className="py-4 items-center justify-center">
          <ActivityIndicator size="small" color={colors.primary} />
          <Muted className="text-xs mt-1">Loading rulebook check...</Muted>
        </View>
      ) : content ? (
        <View className="gap-3 pt-3 border-t border-border">
          <View className="flex-row items-center justify-between flex-wrap gap-2">
            <View className="flex-row items-center gap-2 flex-wrap">
              {content.country ? (
                <View className="bg-muted px-2.5 py-0.5 rounded-full">
                  <Text className="text-xs font-semibold text-foreground">
                    Country: {content.country}
                  </Text>
                </View>
              ) : null}
              {doc?.created_at ? (
                <Text className="text-xs text-muted-foreground">
                  {formatDate(doc.created_at)}
                </Text>
              ) : null}
            </View>

            <View className="flex-row items-center gap-2 flex-wrap">
              <Text
                className="text-xs font-semibold text-success"
                style={{ fontVariant: ["tabular-nums"] }}
              >
                {content.summary.pass} pass
              </Text>
              <Text className="text-xs text-muted-foreground">·</Text>
              <Text
                className="text-xs font-semibold text-warning"
                style={{ fontVariant: ["tabular-nums"] }}
              >
                {content.summary.warning} warning
              </Text>
              <Text className="text-xs text-muted-foreground">·</Text>
              <Text
                className="text-xs font-semibold text-destructive"
                style={{ fontVariant: ["tabular-nums"] }}
              >
                {content.summary.missing} missing
              </Text>
            </View>
          </View>

          {content.explanations_available === false && (
            <View className="bg-warning-soft border border-warning/20 rounded-xl p-3 flex-row items-start gap-2">
              <Icon name="warning" size={16} color={colors.warning} />
              <Text className="text-xs font-medium text-warning flex-1 min-w-0">
                AI explanations are unavailable right now. Rule checks above
                were run by code.
              </Text>
            </View>
          )}

          <View className="gap-3">
            {content.checks.map((check, idx) => {
              const bindingJaList = getUniqueBindingJa(check);

              return (
                <View
                  key={check.id || String(idx)}
                  className="border-t border-border pt-3 gap-2"
                >
                  <View className="flex-row items-start justify-between gap-2">
                    <Text className="text-sm font-semibold text-foreground flex-1 min-w-0">
                      {check.title}
                    </Text>
                    <RuleCheckStatusBadge status={check.status} />
                  </View>

                  <Text className="text-sm text-foreground leading-relaxed">
                    {check.detail}
                  </Text>

                  {check.explanation ? (
                    <View className="border-l-2 border-primary/30 pl-3 flex-row items-start gap-2">
                      <Icon name="ai" size={14} color={colors.primary} />
                      <Text className="text-xs text-foreground leading-relaxed flex-1 min-w-0">
                        {check.explanation}
                      </Text>
                    </View>
                  ) : null}

                  {check.citations.length > 0 && (
                    <View className="gap-1 pt-0.5">
                      {check.citations.map((cit, cIdx) => {
                        const parts = [cit.document_title, cit.heading].filter(
                          (p): p is string => Boolean(p)
                        );
                        const refPrefix = cit.ref ? `[${cit.ref}] ` : "";
                        const noteSuffix = cit.source_note
                          ? ` (${cit.source_note})`
                          : "";
                        return (
                          <Text
                            key={`${cit.citation_id || cIdx}`}
                            className="text-xs text-muted-foreground"
                          >
                            {refPrefix}
                            {parts.join(" — ")}
                            {noteSuffix}
                          </Text>
                        );
                      })}
                    </View>
                  )}

                  {bindingJaList.length > 0 && (
                    <View className="border-l-2 border-border pl-3 gap-1">
                      <Text className="text-xs font-semibold text-foreground">
                        Japanese text (binding)
                      </Text>
                      {bindingJaList.map((ja, jIdx) => (
                        <Text
                          key={jIdx}
                          className="text-xs text-muted-foreground leading-relaxed"
                        >
                          {ja}
                        </Text>
                      ))}
                    </View>
                  )}
                </View>
              );
            })}
          </View>

          {content.binding_ja ? (
            <View className="border-t border-border pt-3 gap-1">
              <Text className="text-xs font-semibold text-foreground">
                Japanese text (binding)
              </Text>
              <Text className="text-xs text-muted-foreground leading-relaxed">
                {content.binding_ja}
              </Text>
            </View>
          ) : null}

          {content.disclaimer ? (
            <Text className="text-xs text-muted-foreground pt-1">
              {content.disclaimer}
            </Text>
          ) : null}
        </View>
      ) : null}
    </Card>
  );
}
