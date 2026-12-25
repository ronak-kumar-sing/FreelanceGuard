import React, { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { Text } from "@/components/reusables/text";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBox,
  H1,
  H2,
  IconButton,
  Loading,
  Muted,
  Screen,
} from "@/components/ui";
import { Icon } from "@/components/icon";
import { useSession } from "@/lib/session";
import { api, ApiError } from "@/lib/api";
import {
  MyRescueInviteOut,
  parsePrivateBrief,
  parseRevealed,
} from "@/lib/types";
import { formatDate, formatMoney } from "@/lib/format";
import { cn } from "@/lib/utils";
import { colors } from "@/lib/theme";

export default function InvitesScreen() {
  const router = useRouter();
  const { user } = useSession();

  const [invites, setInvites] = useState<MyRescueInviteOut[] | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [answeringId, setAnsweringId] = useState<string | null>(null);
  const [answerError, setAnswerError] = useState<string | null>(null);

  const fetchInvites = useCallback(
    async (isRefresh = false) => {
      if (!user) return;
      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);

      try {
        const data = await api<MyRescueInviteOut[]>("/me/rescue-invites");
        setInvites(data);
      } catch (err: unknown) {
        if (err instanceof ApiError) {
          setError(err.message);
        } else if (err instanceof Error) {
          setError(err.message);
        } else {
          setError("Failed to load rescue invites.");
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [user?.id]
  );

  useFocusEffect(
    useCallback(() => {
      fetchInvites();
    }, [fetchInvites])
  );

  useEffect(() => {
    fetchInvites();
  }, [user?.id, fetchInvites]);

  if (!user) {
    return null;
  }

  const handleAnswer = async (inviteId: string, accept: boolean) => {
    if (answeringId) return;
    setAnsweringId(inviteId);
    setAnswerError(null);

    const endpoint = `/me/rescue-invites/${inviteId}/${accept ? "accept" : "decline"}`;

    try {
      await api<MyRescueInviteOut>(endpoint, {
        method: "POST",
      });
      await fetchInvites(true);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setAnswerError(err.message);
      } else if (err instanceof Error) {
        setAnswerError(err.message);
      } else {
        setAnswerError(
          `Failed to ${accept ? "accept" : "decline"} rescue invite.`
        );
      }
    } finally {
      setAnsweringId(null);
    }
  };

  return (
    <Screen>
      <View className="flex-row items-start justify-between gap-3 mb-6">
        <View className="flex-1 min-w-0">
          <H1>My invites</H1>
          <Muted className="mt-0.5">
            Rescue work offers sent to you as a freelancer.
          </Muted>
        </View>
        <IconButton
          icon="refresh"
          label="Refresh"
          onPress={() => fetchInvites(true)}
          loading={refreshing}
          disabled={refreshing || answeringId !== null}
          className="shrink-0"
        />
      </View>

      {error && <ErrorBox message={error} className="mb-4" />}
      {answerError && <ErrorBox message={answerError} className="mb-4" />}

      {loading && !invites ? (
        <Loading message="Loading rescue invites..." />
      ) : invites && invites.length === 0 ? (
        <Card>
          <EmptyState icon="invites" title="No rescue invites yet">
            <Text className="text-sm text-muted-foreground text-center leading-5">
              Rescue invites go to other freelancers that FreelanceGuard matched
              when a client starts a rescue. They are not sent to the client or
              to the freelancer who went silent.
            </Text>

            <View className="border-t border-border pt-3 w-full gap-2 mt-1">
              <Text className="text-sm font-semibold text-foreground">
                How to see one in the demo
              </Text>
              <View className="gap-1.5">
                {[
                  "Log in as Asha (client).",
                  "Open a deal with a ghosted or overdue milestone and tap Start a rescue.",
                  "Find matches, then Send invites.",
                  "Under Invites sent, tap Demo: open as this freelancer. Their invite shows here.",
                ].map((step, index) => (
                  <View key={index} className="flex-row items-start gap-2">
                    <Text className="text-sm font-semibold text-muted-foreground shrink-0">
                      {index + 1}.
                    </Text>
                    <Text className="text-sm text-muted-foreground flex-1 min-w-0">
                      {step}
                    </Text>
                  </View>
                ))}
              </View>
            </View>

            <View className="flex-row flex-wrap items-center justify-center gap-2 mt-1 w-full">
              <Button
                variant="primary"
                icon="home"
                onPress={() => router.push("/")}
                title="Go to my deals"
              />
              <Button
                variant="secondary"
                icon="refresh"
                onPress={() => fetchInvites(true)}
                loading={refreshing}
                disabled={refreshing}
                title="Refresh"
              />
            </View>
          </EmptyState>
        </Card>
      ) : (
        <View className="gap-4">
          {invites?.map((inv) => {
            const brief = parsePrivateBrief(inv.brief);
            const revealed = parseRevealed(inv.revealed);

            return (
              <Card key={inv.id} className="gap-4">
                {/* Header */}
                <View className="flex-row items-start justify-between gap-3 flex-wrap">
                  <View className="flex-row items-start gap-3 flex-1 min-w-[200px]">
                    <View className="pt-1 shrink-0">
                      <Icon name="rescue" size={20} color={colors.destructive} />
                    </View>
                    <View className="flex-1 min-w-0">
                      <View className="flex-row items-center gap-2 mb-1 flex-wrap">
                        <H2>Rescue invite</H2>
                        <Badge status={inv.status} />
                      </View>
                      <View className="flex-row items-center gap-1.5 min-w-0">
                        <Icon name="clock" size={14} color={colors.mutedForeground} />
                        <Text className="text-xs text-muted-foreground flex-1 min-w-0">
                          Answer by {formatDate(inv.expires_at)}
                        </Text>
                      </View>
                    </View>
                  </View>

                  {/* Redaction badge */}
                  {brief && (
                    <View
                      className={cn(
                        "flex-row items-center gap-1.5 px-2.5 py-1 rounded-full self-start max-w-full",
                        brief.redaction === "ai" ? "bg-accent" : "bg-muted"
                      )}
                    >
                      <Icon
                        name="shield"
                        size={14}
                        color={
                          brief.redaction === "ai" ? colors.primary : colors.mutedForeground
                        }
                      />
                      <Text
                        className={cn(
                          "text-xs font-semibold flex-shrink",
                          brief.redaction === "ai"
                            ? "text-primary"
                            : "text-foreground"
                        )}
                      >
                        {brief.redaction === "ai"
                          ? "Private brief · redacted by local AI"
                          : "Private brief · redacted by code rules"}
                      </Text>
                    </View>
                  )}
                </View>

                {/* Revealed banner (after accepting) */}
                {revealed && (
                  <View className="border-t border-border pt-3 flex-row items-start gap-2.5">
                    <View className="pt-0.5 shrink-0">
                      <Icon name="verified" size={18} color={colors.success} />
                    </View>
                    <Text className="text-sm font-semibold text-success flex-1 min-w-0">
                      Now visible to you: client {revealed.client_display_name},
                      project {revealed.deal_title}
                    </Text>
                  </View>
                )}

                {brief && (
                  <View className="gap-4">
                    {/* Skills, Budget, Deadline */}
                    <View className="border-t border-border pt-3 gap-3">
                      {brief.skills.length > 0 && (
                        <View className="flex-row flex-wrap gap-1.5">
                          {brief.skills.map((skill) => (
                            <View
                              key={skill}
                              className="bg-accent px-2.5 py-1 rounded-full"
                            >
                              <Text className="text-xs font-medium text-accent-foreground">
                                {skill}
                              </Text>
                            </View>
                          ))}
                        </View>
                      )}

                      <View className="flex-row flex-wrap gap-4">
                        <View className="min-w-[120px] flex-1 gap-0.5">
                          <Text className="text-xs text-muted-foreground">
                            Budget left
                          </Text>
                          <Text
                            className="text-base font-bold text-foreground"
                            style={{ fontVariant: ["tabular-nums"] }}
                          >
                            {formatMoney(brief.budget_left, brief.currency)}
                          </Text>
                        </View>
                        {brief.deadline ? (
                          <View className="min-w-[120px] flex-1 gap-0.5">
                            <Text className="text-xs text-muted-foreground">
                              Deadline
                            </Text>
                            <Text className="text-base font-bold text-foreground">
                              {formatDate(brief.deadline)}
                            </Text>
                          </View>
                        ) : null}
                      </View>
                    </View>

                    {/* The work */}
                    <View className="border-t border-border pt-3 gap-2.5">
                      <Text className="text-sm font-semibold text-foreground">
                        The work
                      </Text>
                      {brief.milestones.map((m, idx) => (
                        <View
                          key={m.position}
                          className={cn(
                            "gap-1.5",
                            idx > 0 && "border-t border-border pt-2.5"
                          )}
                        >
                          <View className="flex-row items-center justify-between gap-2 flex-wrap">
                            <Text className="text-sm font-semibold text-foreground flex-1 min-w-[160px]">
                              Milestone {m.position}: {m.title}
                            </Text>
                            <View className="bg-muted px-2.5 py-0.5 rounded-full shrink-0">
                              <Text className="text-xs font-medium text-foreground">
                                {m.status}
                              </Text>
                            </View>
                          </View>
                          {m.done_when.map((bullet, bIdx) => (
                            <View
                              key={bIdx}
                              className="flex-row items-start gap-2 pl-0.5"
                            >
                              <View className="pt-0.5 shrink-0">
                                <Icon name="check" size={14} color={colors.success} />
                              </View>
                              <Text className="text-xs text-muted-foreground flex-1 min-w-0 leading-4">
                                {bullet}
                              </Text>
                            </View>
                          ))}
                        </View>
                      ))}
                    </View>

                    {/* Already done */}
                    <View className="border-t border-border pt-3 gap-0.5">
                      <Text className="text-xs font-semibold text-foreground">
                        Already done
                      </Text>
                      <Text className="text-xs text-muted-foreground">
                        {brief.delivered.paid_milestones} milestone(s) paid;{" "}
                        {brief.delivered.files_after_confirm} file(s) shared
                        after confirmation
                      </Text>
                    </View>

                    {/* Summary lines if any */}
                    {brief.summary.length > 0 && (
                      <View className="border-t border-border pt-3 gap-1.5">
                        <Text className="text-xs font-semibold text-foreground">
                          Summary
                        </Text>
                        {brief.summary.map((line, idx) => (
                          <View key={idx} className="flex-row items-start gap-2">
                            <View className="w-1.5 h-1.5 rounded-full bg-muted-foreground mt-1.5 shrink-0" />
                            <Text className="text-xs text-muted-foreground flex-1 min-w-0">
                              {line}
                            </Text>
                          </View>
                        ))}
                      </View>
                    )}

                    {/* Note */}
                    {brief.note ? (
                      <Text className="text-xs text-muted-foreground italic">
                        {brief.note}
                      </Text>
                    ) : null}
                  </View>
                )}

                {/* Actions */}
                {inv.status === "invited" && (
                  <View className="border-t border-border pt-3 flex-row items-center gap-2">
                    <Button
                      variant="primary"
                      icon="check"
                      onPress={() => handleAnswer(inv.id, true)}
                      loading={answeringId === inv.id}
                      disabled={answeringId !== null}
                      title="Accept"
                      className="flex-1"
                    />
                    <Button
                      variant="secondary"
                      icon="close"
                      onPress={() => handleAnswer(inv.id, false)}
                      loading={answeringId === inv.id}
                      disabled={answeringId !== null}
                      title="Decline"
                      className="flex-1"
                    />
                  </View>
                )}

                {inv.status === "accepted" && (
                  <View className="border-t border-border pt-3 flex-row items-start gap-2">
                    <View className="pt-0.5 shrink-0">
                      <Icon name="verified" size={16} color={colors.success} />
                    </View>
                    <Text className="text-xs font-medium text-success flex-1 min-w-0">
                      Accepted. The client now confirms. Then you get the new
                      contract and the handover.
                    </Text>
                  </View>
                )}
              </Card>
            );
          })}
        </View>
      )}
    </Screen>
  );
}
