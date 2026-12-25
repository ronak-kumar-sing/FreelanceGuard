import React, { useCallback, useEffect, useState } from "react";
import { Pressable, View } from "react-native";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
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
} from "../../components/ui";
import { useSession } from "../../lib/session";
import { api, ApiError } from "../../lib/api";
import {
  DealDetailOut,
  parseRescueCandidates,
  parseRescueRole,
  RescueCandidate,
  RescueInviteOut,
  RescueRequestOut,
  RescueRole,
} from "../../lib/types";
import { formatDate, formatMoney } from "../../lib/format";
import { SKILLS } from "../../lib/skills";
import { Text } from "@/components/reusables/text";

export default function RescueScreen() {
  const { dealId } = useLocalSearchParams<{ dealId: string }>();
  const router = useRouter();
  const { user, actAs } = useSession();

  const [deal, setDeal] = useState<DealDetailOut | null>(null);
  const [rescue, setRescue] = useState<RescueRequestOut | null>(null);
  const [invites, setInvites] = useState<RescueInviteOut[] | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Action states
  const [startingRescue, setStartingRescue] = useState(false);
  const [savingSkills, setSavingSkills] = useState(false);
  const [matching, setMatching] = useState(false);
  const [sendingInvites, setSendingInvites] = useState(false);
  const [confirmingInviteId, setConfirmingInviteId] = useState<string | null>(
    null
  );

  // Edit skills state
  const [isEditingSkills, setIsEditingSkills] = useState(false);
  const [selectedSkills, setSelectedSkills] = useState<string[]>([]);

  // Selected candidate ranks for invites
  const [selectedRanks, setSelectedRanks] = useState<number[]>([]);

  const loadData = useCallback(
    async (isRefresh = false) => {
      if (!dealId || !user) return;
      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);

      try {
        const dealRes = await api<DealDetailOut>(`/deals/${dealId}`);
        setDeal(dealRes);

        let rescueRes: RescueRequestOut | null = null;
        try {
          rescueRes = await api<RescueRequestOut>(`/deals/${dealId}/rescue`);
        } catch (err: unknown) {
          if (err instanceof ApiError && err.status === 404) {
            rescueRes = null;
          } else {
            throw err;
          }
        }
        setRescue(rescueRes);

        if (rescueRes) {
          const role = parseRescueRole(rescueRes.role);
          if (role && role.skills) {
            setSelectedSkills(role.skills);
          }
        }

        if (rescueRes && rescueRes.status === "matched") {
          try {
            const invitesRes = await api<RescueInviteOut[]>(
              `/deals/${dealId}/rescue/${rescueRes.id}/invites`
            );
            setInvites(invitesRes);
          } catch {
            setInvites([]);
          }
        } else {
          setInvites(null);
        }
      } catch (err: unknown) {
        if (err instanceof ApiError) {
          setError(err.message);
        } else if (err instanceof Error) {
          setError(err.message);
        } else {
          setError("Failed to load rescue details.");
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [dealId, user?.id]
  );

  useFocusEffect(
    useCallback(() => {
      loadData();
    }, [loadData])
  );

  useEffect(() => {
    if (rescue) {
      const role = parseRescueRole(rescue.role);
      if (role && role.skills) {
        setSelectedSkills(role.skills);
      }
    }
  }, [rescue]);

  if (loading && !deal) {
    return (
      <Screen>
        <Loading message="Loading rescue details..." />
      </Screen>
    );
  }

  if (error && !deal) {
    return (
      <Screen>
        <View className="mb-4">
          <Button
            variant="secondary"
            onPress={() => loadData(true)}
            title="Try again"
          />
        </View>
        <ErrorBox message={error} />
      </Screen>
    );
  }

  if (!user) {
    return null;
  }

  if (!deal) {
    return (
      <Screen>
        <Card>
          <Text className="text-base text-foreground">Deal not found.</Text>
        </Card>
      </Screen>
    );
  }

  const isClient = deal.client_id === user.id;

  if (!isClient) {
    return (
      <Screen>
        <View className="flex-row items-center justify-between mb-6 flex-wrap gap-3">
          <H1>Rescue</H1>
          <Button
            variant="secondary"
            onPress={() => router.push(`/deals/${dealId}`)}
            title="Back to deal"
          />
        </View>
        <Card>
          <Text className="text-base text-foreground">
            Only the client can manage a rescue.
          </Text>
        </Card>
      </Screen>
    );
  }

  const role: RescueRole | null = rescue ? parseRescueRole(rescue.role) : null;
  const candidates: RescueCandidate[] = rescue
    ? parseRescueCandidates(rescue.candidates)
    : [];

  const handleStartRescue = async () => {
    if (startingRescue) return;
    setStartingRescue(true);
    setError(null);

    try {
      const newRescue = await api<RescueRequestOut>(
        `/deals/${dealId}/rescue`,
        {
          method: "POST",
        }
      );
      setRescue(newRescue);
      const parsedRole = parseRescueRole(newRescue.role);
      if (parsedRole && parsedRole.skills) {
        setSelectedSkills(parsedRole.skills);
      }
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to start rescue.");
      }
    } finally {
      setStartingRescue(false);
    }
  };

  const handleToggleSkill = (skill: string) => {
    if (selectedSkills.includes(skill)) {
      setSelectedSkills(selectedSkills.filter((s) => s !== skill));
    } else if (selectedSkills.length < 5) {
      setSelectedSkills([...selectedSkills, skill]);
    }
  };

  const handleSaveSkills = async () => {
    if (!rescue || savingSkills) return;
    if (selectedSkills.length < 1 || selectedSkills.length > 5) {
      setError("Please select between 1 and 5 skills.");
      return;
    }
    setSavingSkills(true);
    setError(null);

    try {
      const updated = await api<RescueRequestOut>(
        `/deals/${dealId}/rescue/${rescue.id}/skills`,
        {
          method: "PUT",
          json: { skills: selectedSkills },
        }
      );
      setRescue(updated);
      setIsEditingSkills(false);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to update skills.");
      }
    } finally {
      setSavingSkills(false);
    }
  };

  const handleMatch = async () => {
    if (!rescue || matching) return;
    setMatching(true);
    setError(null);

    try {
      const matched = await api<RescueRequestOut>(
        `/deals/${dealId}/rescue/${rescue.id}/match`,
        {
          method: "POST",
        }
      );
      setRescue(matched);
      try {
        const invitesRes = await api<RescueInviteOut[]>(
          `/deals/${dealId}/rescue/${rescue.id}/invites`
        );
        setInvites(invitesRes);
      } catch {
        setInvites([]);
      }
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to find replacement freelancers.");
      }
    } finally {
      setMatching(false);
    }
  };

  const handleToggleRank = (rank: number) => {
    if (selectedRanks.includes(rank)) {
      setSelectedRanks(selectedRanks.filter((r) => r !== rank));
    } else if (selectedRanks.length < 3) {
      setSelectedRanks([...selectedRanks, rank]);
    }
  };

  const handleSendInvites = async () => {
    if (!rescue || sendingInvites || selectedRanks.length === 0) return;
    setSendingInvites(true);
    setError(null);

    try {
      const created = await api<RescueInviteOut[]>(
        `/deals/${dealId}/rescue/${rescue.id}/invites`,
        {
          method: "POST",
          json: { ranks: selectedRanks },
        }
      );
      setInvites(created);
      setSelectedRanks([]);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to send invites.");
      }
    } finally {
      setSendingInvites(false);
    }
  };

  const handleConfirmInvite = async (inviteId: string) => {
    if (!rescue || confirmingInviteId) return;
    setConfirmingInviteId(inviteId);
    setError(null);

    try {
      await api<RescueRequestOut>(
        `/deals/${dealId}/rescue/${rescue.id}/confirm`,
        {
          method: "POST",
          json: { invite_id: inviteId },
        }
      );
      await loadData(true);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to confirm rescue invite.");
      }
    } finally {
      setConfirmingInviteId(null);
    }
  };

  return (
    <Screen>
      <View className="flex-row items-center justify-between mb-6 flex-wrap gap-3">
        <View className="flex-1 min-w-[200px]">
          <H1>Rescue</H1>
          <Muted>{deal.title}</Muted>
        </View>
        <View className="flex-row items-center gap-2">
          <Button
            variant="secondary"
            onPress={() => loadData(true)}
            loading={refreshing}
            disabled={
              refreshing || startingRescue || savingSkills || matching || sendingInvites
            }
            title="Refresh"
          />
          <Button
            variant="secondary"
            onPress={() => router.push(`/deals/${dealId}`)}
            title="Back to deal"
          />
        </View>
      </View>

      {error && <ErrorBox message={error} className="mb-4" />}

      {/* A. No rescue yet */}
      {!rescue && (
        <Card className="mb-4">
          <H2 className="mb-2">Find a replacement freelancer</H2>
          <Text className="text-sm text-foreground leading-relaxed mb-4">
            FreelanceGuard finds a replacement freelancer from an opt-in pool. You choose who is
            invited. Each person reads a private brief with no names, contacts or files.
          </Text>
          <Button
            variant="primary"
            onPress={handleStartRescue}
            loading={startingRescue}
            disabled={startingRescue}
            title="Start the rescue"
          />
          {startingRescue && (
            <Text className="text-xs text-muted-foreground mt-3">
              The local AI is reading the unfinished work to suggest skills (about 30 seconds).
            </Text>
          )}
        </Card>
      )}

      {/* B. Status draft */}
      {rescue && rescue.status === "draft" && role && (
        <View className="gap-4 mb-4">
          <Card>
            <View className="flex-row items-center justify-between gap-3 mb-3">
              <H2>Rescue role</H2>
              <Badge status={rescue.status} />
            </View>

            <View className="flex-row flex-wrap items-center justify-between gap-4 py-3 border-t border-b border-border mb-4">
              <View>
                <Muted>Budget left</Muted>
                <Text className="text-base font-bold text-foreground mt-0.5">
                  {formatMoney(role.budget_left, role.currency)}
                </Text>
              </View>
              <View>
                <Muted>Deadline</Muted>
                <Text className="text-sm font-semibold text-foreground mt-0.5">
                  {formatDate(role.deadline)}
                </Text>
              </View>
            </View>

            <Text className="text-sm font-bold text-foreground mb-2">Unfinished work</Text>
            {role.milestones.map((m) => (
              <View
                key={m.position}
                className="bg-muted border border-border rounded-xl p-3 mb-3"
              >
                <View className="flex-row items-center justify-between mb-2 gap-2 flex-wrap">
                  <Text className="text-sm font-bold text-foreground">
                    Milestone {m.position}: {m.title}
                  </Text>
                  {m.movable ? (
                    <View className="bg-success-soft border border-success/20 px-2.5 py-0.5 rounded-full">
                      <Text className="text-xs font-semibold text-success">
                        Moves to the new freelancer
                      </Text>
                    </View>
                  ) : (
                    <View className="bg-warning-soft border border-warning/20 px-2.5 py-0.5 rounded-full">
                      <Text className="text-xs font-semibold text-warning">
                        {m.blocked_reason ?? "Blocked"}
                      </Text>
                    </View>
                  )}
                </View>
                <View className="gap-1 mt-1">
                  {m.done_when.map((dw, i) => (
                    <Text key={i} className="text-xs text-muted-foreground">
                      • {dw}
                    </Text>
                  ))}
                </View>
              </View>
            ))}

            <View className="mt-2 pt-3 border-t border-border">
              <View className="flex-row items-center justify-between mb-2">
                <View className="flex-row items-center gap-2">
                  <Text className="text-sm font-bold text-foreground">Skills</Text>
                  <Text className="text-xs text-muted-foreground">
                    ({role.skills_source === "client" ? "Set by you" : "Suggested by AI"})
                  </Text>
                </View>
                <Pressable
                  onPress={() => setIsEditingSkills(!isEditingSkills)}
                  disabled={savingSkills}
                >
                  <Text className="text-xs font-semibold text-primary">
                    {isEditingSkills ? "Cancel" : "Edit skills"}
                  </Text>
                </Pressable>
              </View>

              <View className="flex-row flex-wrap gap-1.5 mb-3">
                {role.skills.length === 0 ? (
                  <Text className="text-xs text-muted-foreground">No skills set.</Text>
                ) : (
                  role.skills.map((skill) => (
                    <View
                      key={skill}
                      className="bg-accent border border-primary/20 px-2.5 py-1 rounded-full"
                    >
                      <Text className="text-xs font-medium text-primary">{skill}</Text>
                    </View>
                  ))
                )}
              </View>

              {isEditingSkills && (
                <View className="bg-muted border border-border rounded-xl p-3 mb-3">
                  <Text className="text-xs text-muted-foreground mb-2 font-medium">
                    Select 1 to 5 skills: ({selectedSkills.length}/5 selected)
                  </Text>
                  <View className="flex-row flex-wrap gap-1.5 mb-3">
                    {SKILLS.map((skill) => {
                      const isSelected = selectedSkills.includes(skill);
                      return (
                        <Pressable
                          key={skill}
                          onPress={() => handleToggleSkill(skill)}
                          className={`px-2.5 py-1 rounded-full border ${
                            isSelected
                              ? "bg-primary border-primary"
                              : "bg-card border-border active:bg-accent"
                          }`}
                        >
                          <Text
                            className={`text-xs font-medium ${
                              isSelected ? "text-primary-foreground" : "text-foreground"
                            }`}
                          >
                            {skill}
                          </Text>
                        </Pressable>
                      );
                    })}
                  </View>
                  <Button
                    variant="primary"
                    onPress={handleSaveSkills}
                    loading={savingSkills}
                    disabled={
                      savingSkills || selectedSkills.length < 1 || selectedSkills.length > 5
                    }
                    title="Save skills"
                  />
                </View>
              )}
            </View>

            <View className="mt-4 pt-3 border-t border-border">
              <Button
                variant="primary"
                onPress={handleMatch}
                loading={matching}
                disabled={matching || isEditingSkills}
                title="Find replacement freelancers"
              />
              {matching && (
                <Text className="text-xs text-muted-foreground mt-3">
                  Searching the opt-in pool with embeddings, then the local AI writes why each
                  person fits (about 1 minute).
                </Text>
              )}
            </View>
          </Card>
        </View>
      )}

      {/* C. Status matched */}
      {rescue && rescue.status === "matched" && (
        <View className="gap-4 mb-4">
          <Card>
            <View className="flex-row items-center justify-between gap-3 mb-2">
              <H2>Matched candidates</H2>
              <Badge status={rescue.status} />
            </View>
            <Text className="text-xs text-muted-foreground mb-4">
              AI ranked candidates based on profile similarity, skill overlap, and trust history.
              Select up to 3 to send private invites.
            </Text>

            {candidates.length === 0 ? (
              <Text className="text-sm text-muted-foreground py-4">
                No matching candidates found. Try adjusting role skills.
              </Text>
            ) : (
              <View className="gap-3">
                {candidates.map((c) => {
                  const isSelected = selectedRanks.includes(c.rank);
                  const neededSkills = role?.skills ?? [];
                  const scorePercent = Math.round(c.score * 100);

                  return (
                    <View
                      key={c.rank}
                      className="bg-card border border-border rounded-xl p-4 gap-3 shadow-sm"
                    >
                      <View className="flex-row items-start justify-between gap-2">
                        <View className="flex-1">
                          <View className="flex-row items-center gap-2 mb-1 flex-wrap">
                            <Text className="text-sm font-bold text-primary">#{c.rank}</Text>
                            <Text className="text-base font-bold text-foreground flex-1">
                              {c.headline}
                            </Text>
                          </View>
                          <Text className="text-xs font-semibold text-success">
                            {scorePercent}% match
                          </Text>
                        </View>

                        {/* Invite checkbox toggle */}
                        <Pressable
                          onPress={() => handleToggleRank(c.rank)}
                          disabled={!isSelected && selectedRanks.length >= 3}
                          className={`px-3 py-1.5 rounded-lg border flex-row items-center gap-1.5 ${
                            isSelected
                              ? "bg-primary border-primary"
                              : selectedRanks.length >= 3
                              ? "bg-muted border-border opacity-50"
                              : "bg-card border-input active:bg-accent"
                          }`}
                        >
                          <Text
                            className={`text-xs font-semibold ${
                              isSelected ? "text-primary-foreground" : "text-foreground"
                            }`}
                          >
                            {isSelected ? "✓ Invited" : "Invite"}
                          </Text>
                        </Pressable>
                      </View>

                      {/* Skills chips with needed skills highlighted */}
                      <View className="flex-row flex-wrap gap-1.5">
                        {c.skills.map((skill) => {
                          const isNeeded = neededSkills.includes(skill);
                          return (
                            <View
                              key={skill}
                              className={`px-2 py-0.5 rounded-full border ${
                                isNeeded
                                  ? "bg-accent border-primary/20"
                                  : "bg-muted border-border"
                              }`}
                            >
                              <Text
                                className={`text-xs ${
                                  isNeeded
                                    ? "font-semibold text-primary"
                                    : "text-muted-foreground"
                                }`}
                              >
                                {skill}
                              </Text>
                            </View>
                          );
                        })}
                      </View>

                      {/* Why AI or Rule */}
                      {c.why ? (
                        <View className="bg-muted border border-border rounded-lg p-2.5">
                          <Text className="text-xs font-semibold text-foreground">
                            {c.why_source === "ai" ? "Why (AI):" : "Why (rule):"}
                          </Text>
                          <Text className="text-xs italic text-muted-foreground mt-0.5">{c.why}</Text>
                        </View>
                      ) : null}

                      {/* Trust facts, rate, hours, languages */}
                      <View className="flex-row flex-wrap items-center gap-x-4 gap-y-1 text-xs pt-1 border-t border-border">
                        {c.trust ? (
                          <Text className="text-xs text-muted-foreground font-medium">
                            {c.trust.completed_milestones ?? 0} milestones
                            {typeof c.trust.on_time_percent === "number"
                              ? ` · ${c.trust.on_time_percent}% on-time`
                              : ""}
                          </Text>
                        ) : null}
                        <Text className="text-xs text-muted-foreground">
                          {formatMoney(c.rate_min, deal.currency)} -{" "}
                          {formatMoney(c.rate_max, deal.currency)}
                        </Text>
                        <Text className="text-xs text-muted-foreground">{c.hours_per_week} hrs/wk</Text>
                        <Text className="text-xs text-muted-foreground">
                          Lang: {c.languages.join(", ")}
                        </Text>
                      </View>
                    </View>
                  );
                })}
              </View>
            )}

            <View className="mt-4 pt-3 border-t border-border">
              <Button
                variant="primary"
                onPress={handleSendInvites}
                loading={sendingInvites}
                disabled={sendingInvites || selectedRanks.length === 0}
                title={`Send private invites (${selectedRanks.length})`}
              />
              <Text className="text-xs text-muted-foreground mt-2">
                Each person gets a private brief. Your name, contacts and files are shared only
                after they accept and you confirm.
              </Text>
            </View>
          </Card>

          {/* Invites list */}
          {invites && invites.length > 0 && (
            <Card>
              <H2 className="mb-3">Invites sent</H2>
              <View className="gap-2.5">
                {invites.map((inv) => (
                  <View
                    key={inv.id}
                    className="p-3 bg-muted border border-border rounded-xl gap-2"
                  >
                    <View className="flex-row items-center justify-between gap-2 flex-wrap">
                      <View className="flex-row items-center gap-2">
                        <Text className="text-xs font-bold text-primary">#{inv.rank}</Text>
                        <Text className="text-sm font-semibold text-foreground">
                          {inv.headline}
                        </Text>
                      </View>
                      <Badge status={inv.status} />
                    </View>
                    <View className="flex-row items-center justify-between gap-2 pt-1 border-t border-border flex-wrap">
                      <Text className="text-xs text-muted-foreground">
                        Expires {formatDate(inv.expires_at)}
                      </Text>
                      <Button
                        variant="secondary"
                        onPress={async () => {
                          const cand = candidates.find((c) => c.rank === inv.rank);
                          const candUserId = cand?.user_id;
                          if (!candUserId) return;
                          try {
                            await actAs({
                              id: candUserId,
                              name: `Candidate #${inv.rank}`,
                              roleLabel: "Invited freelancer",
                            });
                            router.push("/invites");
                          } catch (err: unknown) {
                            if (err instanceof ApiError) {
                              setError(err.message);
                            } else if (err instanceof Error) {
                              setError(err.message);
                            } else {
                              setError("Failed to switch to candidate.");
                            }
                          }
                        }}
                        title="Demo: open as this freelancer"
                        className="py-1 px-2.5"
                      />
                    </View>
                    {inv.status === "accepted" && rescue.status === "matched" && (
                      <View className="gap-2 pt-2 border-t border-border">
                        <Button
                          variant="primary"
                          onPress={() => handleConfirmInvite(inv.id)}
                          loading={confirmingInviteId === inv.id}
                          disabled={confirmingInviteId !== null}
                          title={`Confirm ${inv.display_name || `Candidate #${inv.rank}`}`}
                        />
                        <Text className="text-xs text-muted-foreground">
                          Confirming creates a new contract with this freelancer for the
                          unfinished work. The money in escrow moves to it when they accept.
                        </Text>
                      </View>
                    )}
                  </View>
                ))}
              </View>
              <Text className="text-xs text-muted-foreground mt-3">
                Demo only: in the real app each freelancer logs in themselves.
              </Text>
            </Card>
          )}

          <Text className="text-xs text-muted-foreground text-center mt-1">
            AI suggests. You choose who to invite.
          </Text>
        </View>
      )}

      {/* D. Status confirmed or closed */}
      {rescue && (rescue.status === "confirmed" || rescue.status === "closed") && (
        <Card className="mb-4">
          <View className="flex-row items-center justify-between gap-3 mb-3">
            <H2>Rescue status</H2>
            <Badge status={rescue.status} />
          </View>
          <Text className="text-sm text-foreground mb-4">
            This rescue is {rescue.status}.
          </Text>

          {rescue.status === "confirmed" && (
            <View className="bg-accent border border-primary/20 rounded-xl p-3.5 mb-4 gap-2.5">
              <Text className="text-xs font-medium text-primary leading-relaxed">
                Next: approve sharing the Handover Pack on this deal page, so the new freelancer can see the delivered work.
              </Text>
              <View className="flex-row">
                <Button
                  variant="secondary"
                  onPress={() => router.push(`/deals/${dealId}`)}
                  title="Go to the deal"
                />
              </View>
            </View>
          )}

          {rescue.new_deal_id && (
            <Button
              variant="primary"
              onPress={() => router.push(`/deals/${rescue.new_deal_id}`)}
              title="Open the new deal"
            />
          )}
        </Card>
      )}
    </Screen>
  );
}
