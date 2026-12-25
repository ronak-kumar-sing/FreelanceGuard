import React, { useState } from "react";
import { ActivityIndicator, Pressable, View } from "react-native";
import { useRouter } from "expo-router";
import { Icon } from "@/components/icon";
import { Text } from "@/components/reusables/text";
import { colors } from "@/lib/theme";
import { cn } from "@/lib/utils";
import {
  Badge,
  Button,
  Card,
  ErrorBox,
  H1,
  Input,
  Label,
  Muted,
  Screen,
  SectionTitle,
  Textarea,
} from "../../components/ui";
import { useSession } from "../../lib/session";
import { api, ApiError } from "../../lib/api";
import {
  ChatDraftOut,
  ClarityGoalIn,
  ClarityOut,
  Country,
  CreateDealIn,
  Currency,
  DealDetailOut,
} from "../../lib/types";
import { fromMinorUnits, toMinorUnits } from "../../lib/format";
import { SAMPLE_CHAT } from "../../lib/sample-data";
import { DEMO_USERS } from "../../lib/demo-users";

interface FormMilestone {
  id: string;
  title: string;
  done_when: string;
  price: string;
  due_date: string;
  evidence: string[];
}

function computeSignature(milestones: FormMilestone[]): string {
  return JSON.stringify(
    milestones.map((m) => ({
      title: m.title.trim(),
      done_when: m.done_when
        .split("\n")
        .map((s) => s.trim())
        .filter((s) => s.length > 0),
    }))
  );
}

export default function NewDealScreen() {
  const router = useRouter();
  const { user, config } = useSession();

  const isAsha =
    user !== null &&
    (user.name === "Asha" ||
      user.name === "Asha Client" ||
      user.id === "00000000-0000-0000-0000-000000000001");

  // Step 1: chat state
  const [chatText, setChatText] = useState("");
  const [drafting, setDrafting] = useState(false);
  const [draftError, setDraftError] = useState<string | null>(null);

  // Step 2: editable draft state
  const [title, setTitle] = useState("");
  const [country, setCountry] = useState<Country | null>(null);
  const [missingInfo, setMissingInfo] = useState<string[]>([]);
  const [milestones, setMilestones] = useState<FormMilestone[]>([]);

  // Derived currency following country
  const currency: Currency | null =
    country === "IN" ? "INR" : country === "JP" ? "JPY" : null;

  // Clarity check state
  const [checkingClarity, setCheckingClarity] = useState(false);
  const [clarityError, setClarityError] = useState<string | null>(null);
  const [clarityResults, setClarityResults] = useState<ClarityOut[] | null>(
    null
  );
  const [checkedSignature, setCheckedSignature] = useState<string | null>(null);

  // Step 3: create deal state
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [createNeedsVerify, setCreateNeedsVerify] = useState(false);

  if (!user) {
    return null;
  }

  if (!isAsha) {
    return (
      <Screen>
        <View className="mb-6">
          <H1>New deal</H1>
        </View>
        <Card>
          <Text className="text-base text-foreground">
            Switch to Asha (client) to create a deal.
          </Text>
        </Card>
      </Screen>
    );
  }

  // Handle Step 1 AI drafting
  const handleDraftFromChat = async () => {
    if (!chatText.trim()) return;
    setDrafting(true);
    setDraftError(null);

    try {
      const draft = await api<ChatDraftOut>("/ai/chat-to-deal", {
        method: "POST",
        json: { chat_text: chatText },
      });

      setTitle(draft.title ?? "");
      setCountry(draft.country);
      setMissingInfo(draft.missing_info ?? []);

      const draftPriceCurrency =
        draft.currency ?? (draft.country === "IN" ? "INR" : "JPY");

      const nextMilestones: FormMilestone[] = (draft.milestones ?? []).map(
        (m, idx) => ({
          id: `m-${Date.now()}-${idx}`,
          title: m.title ?? "",
          done_when: (m.done_when ?? []).join("\n"),
          price:
            m.price !== null && m.price !== undefined
              ? fromMinorUnits(m.price, draftPriceCurrency)
              : "",
          due_date: m.due_date ?? "",
          evidence: m.evidence ?? [],
        })
      );

      setMilestones(nextMilestones);
      setClarityResults(null);
      setCheckedSignature(null);
      setClarityError(null);
      setCreateError(null);
      setCreateNeedsVerify(false);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setDraftError(err.message);
      } else if (err instanceof Error) {
        setDraftError(err.message);
      } else {
        setDraftError("Failed to draft deal from chat.");
      }
    } finally {
      setDrafting(false);
    }
  };

  const handleCountryChange = (c: Country) => {
    setCountry(c);
  };

  const addMilestone = () => {
    setMilestones((prev) => [
      ...prev,
      {
        id: `m-${Date.now()}-${prev.length}`,
        title: "",
        done_when: "",
        price: "",
        due_date: "",
        evidence: [],
      },
    ]);
  };

  const removeMilestone = (index: number) => {
    setMilestones((prev) => prev.filter((_, idx) => idx !== index));
    if (clarityResults) {
      setClarityResults((prev) =>
        prev ? prev.filter((_, idx) => idx !== index) : null
      );
    }
  };

  const updateMilestone = (
    index: number,
    field: keyof FormMilestone,
    value: string
  ) => {
    setMilestones((prev) => {
      const updated = [...prev];
      updated[index] = { ...updated[index], [field]: value };
      return updated;
    });
  };

  // Clarity Check
  const handleCheckClarity = async () => {
    if (milestones.length === 0) {
      setClarityError("Add at least one milestone to check clarity.");
      return;
    }

    setCheckingClarity(true);
    setClarityError(null);

    const goals: ClarityGoalIn[] = milestones.map((m) => ({
      title: m.title.trim(),
      done_when: m.done_when
        .split("\n")
        .map((s) => s.trim())
        .filter((s) => s.length > 0),
    }));

    try {
      const results = await api<ClarityOut[]>("/ai/clarity-check", {
        method: "POST",
        json: { goals },
      });

      setClarityResults(results);
      setCheckedSignature(computeSignature(milestones));
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setClarityError(err.message);
      } else if (err instanceof Error) {
        setClarityError(err.message);
      } else {
        setClarityError("Failed to check clarity.");
      }
    } finally {
      setCheckingClarity(false);
    }
  };

  const handleApplySuggestion = (index: number, suggestions: string[]) => {
    setMilestones((prev) => {
      const updated = [...prev];
      updated[index] = {
        ...updated[index],
        done_when: suggestions.join("\n"),
      };
      return updated;
    });
  };

  // Step 3: Validate and create deal
  const currentSignature = computeSignature(milestones);
  const isSignatureMatching =
    checkedSignature !== null && currentSignature === checkedSignature;
  const isFormChangedSinceCheck =
    clarityResults !== null && !isSignatureMatching;

  const allMilestonesPassed =
    clarityResults !== null &&
    clarityResults.length === milestones.length &&
    clarityResults.every((r) => r.passed);

  const allPricesValid =
    currency !== null &&
    milestones.length > 0 &&
    milestones.every((m) => {
      const p = toMinorUnits(m.price, currency);
      return p !== null && p > 0;
    });

  const allDueDatesValid =
    milestones.length > 0 &&
    milestones.every((m) => /^\d{4}-\d{2}-\d{2}$/.test(m.due_date.trim()));

  const allTitlesAndGoalsNonEmpty =
    title.trim().length > 0 &&
    milestones.length > 0 &&
    milestones.every(
      (m) =>
        m.title.trim().length > 0 &&
        m.done_when.split("\n").some((s) => s.trim().length > 0)
    );

  const canCreateDeal =
    country !== null &&
    currency !== null &&
    isSignatureMatching &&
    allMilestonesPassed &&
    allPricesValid &&
    allDueDatesValid &&
    allTitlesAndGoalsNonEmpty;

  const handleCreateDeal = async () => {
    if (!canCreateDeal || country === null || currency === null) return;
    setCreating(true);
    setCreateError(null);
    setCreateNeedsVerify(false);

    const kenjiFromConfig = config?.demo_users?.find(
      (u) => u.role_label === "Freelancer"
    );
    const kenji = DEMO_USERS.find((u) => u.name === "Kenji");
    const freelancerId =
      kenjiFromConfig?.id ??
      kenji?.id ??
      "00000000-0000-0000-0000-000000000002";

    const payload: CreateDealIn = {
      title: title.trim(),
      country,
      currency,
      milestones: milestones.map((m) => ({
        title: m.title.trim(),
        done_when: m.done_when
          .split("\n")
          .map((s) => s.trim())
          .filter((s) => s.length > 0),
        price: toMinorUnits(m.price, currency)!,
        due_date: m.due_date.trim(),
      })),
      freelancer_id: freelancerId,
    };

    try {
      const deal = await api<DealDetailOut>("/deals", {
        method: "POST",
        json: payload,
      });

      router.push(`/deals/${deal.id}`);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setCreateError(err.message);
        setCreateNeedsVerify(
          err.status === 403 &&
            err.message.toLowerCase().includes("verify your email")
        );
      } else if (err instanceof Error) {
        setCreateError(err.message);
      } else {
        setCreateError("Failed to create deal.");
      }
    } finally {
      setCreating(false);
    }
  };

  const priceUnitLabel =
    currency === "INR"
      ? "Price (₹)"
      : currency === "JPY"
      ? "Price (¥, whole yen)"
      : "Price";

  return (
    <Screen>
      <View className="mb-6">
        <H1>New deal</H1>
      </View>

      <View className="gap-6">
        {/* Step 1: Paste the chat */}
        <View className="gap-3">
          <SectionTitle title="1. Paste the chat" />
          <Card className="gap-4">
            <View className="gap-1.5">
              <Label nativeID="new-deal-chat-label">
                Paste your chat with the freelancer
              </Label>
              <Textarea
                aria-labelledby="new-deal-chat-label"
                value={chatText}
                onChangeText={setChatText}
                placeholder="Paste your chat here..."
                multiline
                numberOfLines={6}
                textAlignVertical="top"
                className={cn("min-h-[120px] rounded-xl bg-card shadow-none")}
              />
            </View>

            <View className="flex-row flex-wrap items-center gap-3">
              <Button
                variant="secondary"
                onPress={() => setChatText(SAMPLE_CHAT)}
                title="Use sample chat"
                disabled={drafting}
              />
              <Button
                variant="primary"
                onPress={handleDraftFromChat}
                title="Draft the deal with AI"
                loading={drafting}
                disabled={drafting || !chatText.trim()}
              />
            </View>

            {drafting && (
              <View className="bg-accent border border-primary/20 rounded-xl p-3.5 flex-row items-center gap-3">
                <ActivityIndicator size="small" color={colors.primary} />
                <Text className="text-sm font-medium text-primary flex-1">
                  The local AI (Ollama) is reading the chat. This can take about
                  a minute.
                </Text>
              </View>
            )}

            {draftError && <ErrorBox message={draftError} />}
          </Card>
        </View>

        {/* Step 2: Check the draft */}
        <View className="gap-3">
          <SectionTitle title="2. Check the draft" />
          <Card className="gap-4">
            {missingInfo.length > 0 && (
              <View className="bg-warning-soft border border-warning/20 rounded-xl p-3.5 flex-row items-start gap-2.5">
                <Icon name="ai" size={16} color={colors.primary} />
                <Text className="text-sm font-medium text-warning flex-1">
                  The AI could not find: {missingInfo.join("; ")}
                </Text>
              </View>
            )}

            {/* Title */}
            <View className="gap-1.5">
              <Label nativeID="new-deal-title-label">Deal title</Label>
              <Input
                aria-labelledby="new-deal-title-label"
                value={title}
                onChangeText={setTitle}
                placeholder="e.g. Ramen Shop Website"
                className={cn("h-12 sm:h-12 rounded-xl bg-card shadow-none")}
              />
            </View>

            {/* Country and Currency */}
            <View className="flex-row flex-wrap items-start gap-6">
              <View className="gap-1.5">
                <Label>Country</Label>
                <View className="flex-row items-center gap-2">
                  <Pressable
                    onPress={() => handleCountryChange("JP")}
                    accessibilityRole="button"
                    accessibilityState={{ selected: country === "JP" }}
                    className={cn(
                      "min-h-11 justify-center px-4 rounded-full border",
                      country === "JP"
                        ? "bg-primary border-primary"
                        : "bg-card border-input active:bg-muted"
                    )}
                  >
                    <Text
                      className={cn(
                        "text-xs font-semibold",
                        country === "JP"
                          ? "text-primary-foreground"
                          : "text-foreground"
                      )}
                    >
                      Japan
                    </Text>
                  </Pressable>
                  <Pressable
                    onPress={() => handleCountryChange("IN")}
                    accessibilityRole="button"
                    accessibilityState={{ selected: country === "IN" }}
                    className={cn(
                      "min-h-11 justify-center px-4 rounded-full border",
                      country === "IN"
                        ? "bg-primary border-primary"
                        : "bg-card border-input active:bg-muted"
                    )}
                  >
                    <Text
                      className={cn(
                        "text-xs font-semibold",
                        country === "IN"
                          ? "text-primary-foreground"
                          : "text-foreground"
                      )}
                    >
                      India
                    </Text>
                  </Pressable>
                </View>
              </View>

              <View className="gap-1.5">
                <Label>Currency (read-only)</Label>
                <View className="min-h-11 justify-center">
                  <Text className="text-sm font-semibold text-foreground">
                    {currency ?? "—"}
                  </Text>
                </View>
                {currency === null && (
                  <Muted className="text-xs">Pick a country first.</Muted>
                )}
              </View>
            </View>

            {/* Milestones list */}
            <View className="pt-4 border-t border-border gap-4">
              <Text className="text-sm font-semibold text-foreground">
                Milestones
              </Text>

              {milestones.length === 0 ? (
                <View className="py-4 border-t border-b border-border items-center">
                  <Muted>
                    No milestones yet. Draft with AI or add one below.
                  </Muted>
                </View>
              ) : (
                <View className="gap-4">
                  {milestones.map((m, idx) => {
                    const clarityResult = clarityResults
                      ? clarityResults[idx]
                      : null;

                    return (
                      <View
                        key={m.id}
                        className={cn(
                          "gap-3",
                          idx > 0 && "pt-4 border-t border-border"
                        )}
                      >
                        <View className="flex-row items-center justify-between gap-2">
                          <Text className="text-sm font-semibold text-foreground">
                            Milestone {idx + 1}
                          </Text>
                          <Button
                            variant="ghost"
                            size="sm"
                            onPress={() => removeMilestone(idx)}
                            title="Remove"
                          />
                        </View>

                        {/* Milestone title */}
                        <View className="gap-1.5">
                          <Label nativeID={`milestone-title-${m.id}`}>
                            Title
                          </Label>
                          <Input
                            aria-labelledby={`milestone-title-${m.id}`}
                            value={m.title}
                            onChangeText={(val) =>
                              updateMilestone(idx, "title", val)
                            }
                            placeholder="e.g. Home page"
                            className={cn(
                              "h-12 sm:h-12 rounded-xl bg-card shadow-none"
                            )}
                          />
                        </View>

                        {/* Done when */}
                        <View className="gap-1.5">
                          <Label nativeID={`milestone-done-${m.id}`}>
                            Done when (one item per line)
                          </Label>
                          <Textarea
                            aria-labelledby={`milestone-done-${m.id}`}
                            value={m.done_when}
                            onChangeText={(val) =>
                              updateMilestone(idx, "done_when", val)
                            }
                            placeholder="5 photos and 200-word story&#10;Mobile friendly&#10;Loads in under 3 seconds"
                            multiline
                            numberOfLines={3}
                            textAlignVertical="top"
                            className={cn(
                              "min-h-[96px] rounded-xl bg-card shadow-none"
                            )}
                          />
                        </View>

                        {/* Price and Due date */}
                        <View className="flex-row flex-wrap gap-3">
                          <View className="flex-1 min-w-[130px] gap-1.5">
                            <Label nativeID={`milestone-price-${m.id}`}>
                              {priceUnitLabel}
                            </Label>
                            <Input
                              aria-labelledby={`milestone-price-${m.id}`}
                              value={m.price}
                              onChangeText={(val) =>
                                updateMilestone(idx, "price", val)
                              }
                              placeholder={
                                currency === "INR"
                                  ? "e.g. 1234.50"
                                  : "e.g. 60000"
                              }
                              keyboardType="numeric"
                              className={cn(
                                "h-12 sm:h-12 rounded-xl bg-card shadow-none"
                              )}
                            />
                          </View>
                          <View className="flex-1 min-w-[130px] gap-1.5">
                            <Label nativeID={`milestone-due-${m.id}`}>
                              Due date (YYYY-MM-DD)
                            </Label>
                            <Input
                              aria-labelledby={`milestone-due-${m.id}`}
                              value={m.due_date}
                              onChangeText={(val) =>
                                updateMilestone(idx, "due_date", val)
                              }
                              placeholder="2026-12-15"
                              className={cn(
                                "h-12 sm:h-12 rounded-xl bg-card shadow-none"
                              )}
                            />
                          </View>
                        </View>

                        {/* Evidence */}
                        {m.evidence && m.evidence.length > 0 && (
                          <Text className="text-xs text-muted-foreground italic">
                            From the chat: {m.evidence.join("; ")}
                          </Text>
                        )}

                        {/* Per-milestone Clarity feedback */}
                        {clarityResult && (
                          <View
                            className={cn(
                              "rounded-xl p-3.5 gap-2 border",
                              clarityResult.passed
                                ? "bg-success-soft border-success/20"
                                : "bg-destructive-soft border-destructive/20"
                            )}
                          >
                            <View className="flex-row items-center justify-between gap-2 flex-wrap">
                              <View className="flex-row items-center gap-2">
                                <Badge
                                  status={clarityResult.passed ? "pass" : "fail"}
                                  label={clarityResult.passed ? "Pass" : "Fail"}
                                />
                                <Text
                                  className="text-xs font-semibold text-foreground"
                                  style={{ fontVariant: ["tabular-nums"] }}
                                >
                                  Score: {clarityResult.score}
                                </Text>
                              </View>
                              <Icon name="ai" size={14} color={colors.primary} />
                            </View>

                            {clarityResult.problems &&
                              clarityResult.problems.length > 0 && (
                                <View className="gap-1">
                                  {clarityResult.problems.map((prob, pIdx) => (
                                    <View
                                      key={pIdx}
                                      className="flex-row items-start gap-2"
                                    >
                                      <View className="w-1.5 h-1.5 rounded-full bg-destructive mt-1.5 shrink-0" />
                                      <Text className="text-xs text-destructive flex-1">
                                        {prob}
                                      </Text>
                                    </View>
                                  ))}
                                </View>
                              )}

                            {!clarityResult.passed &&
                              clarityResult.suggested_done_when &&
                              clarityResult.suggested_done_when.length > 0 && (
                                <View className="pt-2 border-t border-destructive/20 items-start">
                                  <Button
                                    variant="secondary"
                                    size="sm"
                                    onPress={() =>
                                      handleApplySuggestion(
                                        idx,
                                        clarityResult.suggested_done_when
                                      )
                                    }
                                    title="Use the AI's suggestion"
                                  />
                                </View>
                              )}
                          </View>
                        )}
                      </View>
                    );
                  })}
                </View>
              )}

              <View className="items-start">
                <Button
                  variant="secondary"
                  onPress={addMilestone}
                  title="Add milestone"
                />
              </View>
            </View>

            {/* Clarity Gate */}
            <View className="pt-4 border-t border-border gap-3">
              <Muted>
                Check that every milestone deliverable is objective and checkable
                before locking into contract.
              </Muted>

              {isFormChangedSinceCheck && (
                <View className="bg-warning-soft border border-warning/20 rounded-xl p-3">
                  <Text className="text-xs font-semibold text-warning">
                    Changed since the check: check again.
                  </Text>
                </View>
              )}

              <View className="flex-row items-center gap-3">
                <Button
                  variant="primary"
                  onPress={handleCheckClarity}
                  title="Check clarity"
                  loading={checkingClarity}
                  disabled={checkingClarity || milestones.length === 0}
                />
              </View>

              {clarityError && <ErrorBox message={clarityError} />}
            </View>
          </Card>
        </View>

        {/* Step 3: Create the deal */}
        <View className="gap-3">
          <SectionTitle title="3. Create the deal" />
          <Card className="gap-3">
            {createError && (
              <ErrorBox message={createError}>
                {createNeedsVerify ? (
                  <View className="flex-row">
                    <Button
                      variant="secondary"
                      size="sm"
                      onPress={() => router.push("/inbox")}
                      title="Open demo inbox"
                    />
                  </View>
                ) : null}
              </ErrorBox>
            )}

            <Text className="text-xs text-muted-foreground">
              This deal goes to Kenji, the demo freelancer. Inviting a freelancer
              by email is not built yet.
            </Text>

            <Button
              variant="primary"
              onPress={handleCreateDeal}
              title="Create deal"
              loading={creating}
              disabled={creating || !canCreateDeal}
            />

            <View className="flex-row items-center justify-center gap-1.5">
              <Icon name="ai" size={14} color={colors.primary} />
              <Text className="text-xs text-muted-foreground text-center shrink">
                The AI only drafts. You decide what goes into the contract.
              </Text>
            </View>
          </Card>
        </View>
      </View>
    </Screen>
  );
}
