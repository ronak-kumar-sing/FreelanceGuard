import React, { useCallback, useEffect, useState } from "react";
import { Text, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import {
  Badge,
  Button,
  Card,
  ErrorBox,
  H1,
  H2,
  Loading,
  Muted,
  Screen,
} from "../components/ui";
import { useSession } from "../lib/session";
import { api, ApiError } from "../lib/api";
import {
  MyRescueInviteOut,
  parsePrivateBrief,
  parseRevealed,
} from "../lib/types";
import { formatDate, formatMoney } from "../lib/format";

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
      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);

      try {
        const data = await api<MyRescueInviteOut[]>("/me/rescue-invites", {
          userId: user.id,
        });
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
    [user.id]
  );

  useFocusEffect(
    useCallback(() => {
      fetchInvites();
    }, [fetchInvites])
  );

  useEffect(() => {
    fetchInvites();
  }, [user.id, fetchInvites]);

  const handleAnswer = async (inviteId: string, accept: boolean) => {
    if (answeringId) return;
    setAnsweringId(inviteId);
    setAnswerError(null);

    const endpoint = `/me/rescue-invites/${inviteId}/${accept ? "accept" : "decline"}`;

    try {
      await api<MyRescueInviteOut>(endpoint, {
        method: "POST",
        userId: user.id,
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
      <View className="flex-row items-center justify-between mb-6 flex-wrap gap-3">
        <H1>My invites</H1>
        <View className="flex-row items-center gap-2">
          <Button
            variant="secondary"
            onPress={() => fetchInvites(true)}
            loading={refreshing}
            disabled={refreshing || answeringId !== null}
            title="Refresh"
          />
          <Button
            variant="secondary"
            onPress={() => router.push("/")}
            title="Deals"
          />
        </View>
      </View>

      {error && <ErrorBox message={error} className="mb-4" />}
      {answerError && <ErrorBox message={answerError} className="mb-4" />}

      {loading && !invites ? (
        <Loading message="Loading rescue invites..." />
      ) : invites && invites.length === 0 ? (
        <Card className="items-center py-12 gap-4">
          <Text className="text-base text-slate-600 font-medium">
            No rescue invites.
          </Text>
          <Button
            variant="secondary"
            onPress={() => fetchInvites(true)}
            loading={refreshing}
            title="Refresh"
          />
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
                  <View className="flex-1 min-w-[180px]">
                    <View className="flex-row items-center gap-2 mb-1 flex-wrap">
                      <H2>Rescue invite</H2>
                      <Badge status={inv.status} />
                    </View>
                    <Text className="text-xs text-slate-500">
                      Answer by {formatDate(inv.expires_at)}
                    </Text>
                  </View>

                  {/* Redaction badge */}
                  {brief && (
                    <View
                      className={`px-2.5 py-0.5 rounded-full border ${
                        brief.redaction === "ai"
                          ? "bg-purple-50 border-purple-200"
                          : "bg-slate-100 border-slate-200"
                      }`}
                    >
                      <Text
                        className={`text-xs font-semibold ${
                          brief.redaction === "ai"
                            ? "text-purple-700"
                            : "text-slate-700"
                        }`}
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
                  <View className="bg-emerald-50 border border-emerald-200 rounded-xl p-3.5">
                    <Text className="text-sm font-semibold text-emerald-800">
                      Now visible to you: client {revealed.client_display_name},
                      project {revealed.deal_title}
                    </Text>
                  </View>
                )}

                {brief && (
                  <View className="gap-4">
                    {/* Skills, Budget, Deadline */}
                    <View className="py-3 border-t border-b border-slate-100 gap-3">
                      <View className="flex-row flex-wrap gap-1.5">
                        {brief.skills.map((skill) => (
                          <View
                            key={skill}
                            className="bg-indigo-50 border border-indigo-200 px-2.5 py-0.5 rounded-full"
                          >
                            <Text className="text-xs font-medium text-indigo-700">
                              {skill}
                            </Text>
                          </View>
                        ))}
                      </View>

                      <View className="flex-row flex-wrap items-center justify-between gap-4 pt-1">
                        <View>
                          <Muted>Budget left</Muted>
                          <Text className="text-base font-bold text-slate-900 mt-0.5">
                            {formatMoney(brief.budget_left, brief.currency)}
                          </Text>
                        </View>
                        {brief.deadline ? (
                          <View>
                            <Muted>Deadline</Muted>
                            <Text className="text-sm font-semibold text-slate-800 mt-0.5">
                              {formatDate(brief.deadline)}
                            </Text>
                          </View>
                        ) : null}
                      </View>
                    </View>

                    {/* The work */}
                    <View className="gap-2">
                      <Text className="text-sm font-bold text-slate-900">
                        The work
                      </Text>
                      {brief.milestones.map((m) => (
                        <View
                          key={m.position}
                          className="bg-slate-50 border border-slate-200 rounded-xl p-3 gap-1.5"
                        >
                          <View className="flex-row items-center justify-between gap-2 flex-wrap">
                            <Text className="text-sm font-bold text-slate-900">
                              Milestone {m.position}: {m.title}
                            </Text>
                            <View className="bg-slate-200 px-2.5 py-0.5 rounded-full">
                              <Text className="text-xs font-medium text-slate-700">
                                {m.status}
                              </Text>
                            </View>
                          </View>
                          {m.done_when.map((bullet, idx) => (
                            <Text
                              key={idx}
                              className="text-xs text-slate-600 pl-1"
                            >
                              • {bullet}
                            </Text>
                          ))}
                        </View>
                      ))}
                    </View>

                    {/* Already done */}
                    <View className="bg-slate-50 border border-slate-100 rounded-xl p-3">
                      <Text className="text-xs font-bold text-slate-800 mb-0.5">
                        Already done
                      </Text>
                      <Text className="text-xs text-slate-600">
                        {brief.delivered.paid_milestones} milestone(s) paid;{" "}
                        {brief.delivered.files_after_confirm} file(s) shared
                        after confirmation
                      </Text>
                    </View>

                    {/* Summary lines if any */}
                    {brief.summary.length > 0 && (
                      <View className="bg-slate-50 border border-slate-100 rounded-xl p-3 gap-1">
                        <Text className="text-xs font-bold text-slate-800 mb-0.5">
                          Summary
                        </Text>
                        {brief.summary.map((line, idx) => (
                          <Text key={idx} className="text-xs text-slate-600">
                            • {line}
                          </Text>
                        ))}
                      </View>
                    )}

                    {/* Note */}
                    {brief.note ? (
                      <Text className="text-xs text-slate-500 italic">
                        {brief.note}
                      </Text>
                    ) : null}
                  </View>
                )}

                {/* Actions */}
                {inv.status === "invited" && (
                  <View className="flex-row items-center gap-2 pt-3 border-t border-slate-100">
                    <Button
                      variant="primary"
                      onPress={() => handleAnswer(inv.id, true)}
                      loading={answeringId === inv.id}
                      disabled={answeringId !== null}
                      title="Accept"
                      className="flex-1"
                    />
                    <Button
                      variant="secondary"
                      onPress={() => handleAnswer(inv.id, false)}
                      loading={answeringId === inv.id}
                      disabled={answeringId !== null}
                      title="Decline"
                      className="flex-1"
                    />
                  </View>
                )}

                {inv.status === "accepted" && (
                  <View className="bg-emerald-50 border border-emerald-100 rounded-xl p-3 mt-1">
                    <Text className="text-xs font-medium text-emerald-800">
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
