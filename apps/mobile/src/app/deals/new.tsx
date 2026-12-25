import React, { useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  Text,
  TextInput,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import {
  Badge,
  Button,
  Card,
  ErrorBox,
  H1,
  H2,
  Muted,
  Screen,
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

  // Step 3: Clarity check state
  const [checkingClarity, setCheckingClarity] = useState(false);
  const [clarityError, setClarityError] = useState<string | null>(null);
  const [clarityResults, setClarityResults] = useState<ClarityOut[] | null>(
    null
  );
  const [checkedSignature, setCheckedSignature] = useState<string | null>(null);

  // Step 4: create deal state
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
          <Text className="text-base text-slate-700">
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

  // Step 3: Clarity Check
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

  // Step 4: Validate and create deal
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

      {/* Step 1: The chat */}
      <Card className="mb-6">
        <H2 className="mb-2">Step 1: The chat</H2>
        <Text className="text-sm text-slate-700 font-medium mb-2">
          Paste your chat with the freelancer
        </Text>
        <TextInput
          value={chatText}
          onChangeText={setChatText}
          placeholder="Paste your chat here..."
          multiline
          numberOfLines={6}
          textAlignVertical="top"
          className="bg-white border border-slate-300 rounded-xl p-3 text-sm text-slate-900 mb-3 min-h-[120px]"
        />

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
          <View className="bg-indigo-50 border border-indigo-200 rounded-xl p-3.5 mt-3 flex-row items-center gap-3">
            <ActivityIndicator size="small" color="#4f46e5" />
            <Text className="text-sm font-medium text-indigo-900 flex-1">
              The local AI (Ollama) is reading the chat. This can take about a
              minute.
            </Text>
          </View>
        )}

        {draftError && <ErrorBox message={draftError} className="mt-3" />}
      </Card>

      {/* Step 2: The editable draft */}
      <Card className="mb-6">
        <H2 className="mb-3">Step 2: The editable draft</H2>

        {missingInfo.length > 0 && (
          <View className="bg-amber-50 border border-amber-200 rounded-xl p-3.5 mb-4">
            <Text className="text-sm font-medium text-amber-800">
              The AI could not find: {missingInfo.join("; ")}
            </Text>
          </View>
        )}

        {/* Title */}
        <View className="mb-4">
          <Text className="text-xs font-semibold text-slate-700 mb-1">
            Deal title
          </Text>
          <TextInput
            value={title}
            onChangeText={setTitle}
            placeholder="e.g. Ramen Shop Website"
            className="bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900"
          />
        </View>

        {/* Country and Currency */}
        <View className="flex-row flex-wrap items-center gap-6 mb-4">
          <View>
            <Text className="text-xs font-semibold text-slate-700 mb-1">
              Country
            </Text>
            <View className="flex-row items-center gap-2">
              <Pressable
                onPress={() => handleCountryChange("JP")}
                className={`px-3 py-1.5 rounded-full border ${
                  country === "JP"
                    ? "bg-indigo-600 border-indigo-600"
                    : "bg-white border-slate-300 active:bg-slate-100"
                }`}
              >
                <Text
                  className={`text-xs font-semibold ${
                    country === "JP" ? "text-white" : "text-slate-700"
                  }`}
                >
                  Japan
                </Text>
              </Pressable>
              <Pressable
                onPress={() => handleCountryChange("IN")}
                className={`px-3 py-1.5 rounded-full border ${
                  country === "IN"
                    ? "bg-indigo-600 border-indigo-600"
                    : "bg-white border-slate-300 active:bg-slate-100"
                }`}
              >
                <Text
                  className={`text-xs font-semibold ${
                    country === "IN" ? "text-white" : "text-slate-700"
                  }`}
                >
                  India
                </Text>
              </Pressable>
            </View>
          </View>

          <View>
            <Text className="text-xs font-semibold text-slate-700 mb-1">
              Currency (read-only)
            </Text>
            <View className="bg-slate-100 border border-slate-200 rounded-lg px-3 py-1.5 self-start">
              <Text className="text-sm font-semibold text-slate-700">
                {currency ?? "—"}
              </Text>
            </View>
            {currency === null && (
              <Muted className="text-xs mt-1">Pick a country first.</Muted>
            )}
          </View>
        </View>

        {/* Milestones list */}
        <View className="mb-4">
          <Text className="text-sm font-semibold text-slate-800 mb-2">
            Milestones
          </Text>

          {milestones.length === 0 ? (
            <View className="bg-slate-50 border border-slate-200 border-dashed rounded-xl p-4 items-center">
              <Muted>No milestones yet. Draft with AI or add one below.</Muted>
            </View>
          ) : (
            <View className="gap-4">
              {milestones.map((m, idx) => {
                const clarityResult = clarityResults ? clarityResults[idx] : null;

                return (
                  <View
                    key={m.id}
                    className="bg-slate-50 border border-slate-200 rounded-xl p-4 gap-3"
                  >
                    <View className="flex-row items-center justify-between">
                      <Text className="text-xs font-bold uppercase tracking-wider text-indigo-600">
                        Milestone {idx + 1}
                      </Text>
                      <Button
                        variant="secondary"
                        onPress={() => removeMilestone(idx)}
                        title="Remove"
                        className="py-1 px-2.5"
                      />
                    </View>

                    {/* Milestone title */}
                    <View>
                      <Text className="text-xs font-semibold text-slate-700 mb-1">
                        Title
                      </Text>
                      <TextInput
                        value={m.title}
                        onChangeText={(val) =>
                          updateMilestone(idx, "title", val)
                        }
                        placeholder="e.g. Home page"
                        className="bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900"
                      />
                    </View>

                    {/* Done when */}
                    <View>
                      <Text className="text-xs font-semibold text-slate-700 mb-1">
                        Done when (one item per line)
                      </Text>
                      <TextInput
                        value={m.done_when}
                        onChangeText={(val) =>
                          updateMilestone(idx, "done_when", val)
                        }
                        placeholder="5 photos and 200-word story&#10;Mobile friendly&#10;Loads in under 3 seconds"
                        multiline
                        numberOfLines={3}
                        textAlignVertical="top"
                        className="bg-white border border-slate-300 rounded-lg p-2.5 text-sm text-slate-900 min-h-[72px]"
                      />
                    </View>

                    {/* Price and Due date */}
                    <View className="flex-row flex-wrap gap-3">
                      <View className="flex-1 min-w-[130px]">
                        <Text className="text-xs font-semibold text-slate-700 mb-1">
                          {priceUnitLabel}
                        </Text>
                        <TextInput
                          value={m.price}
                          onChangeText={(val) =>
                            updateMilestone(idx, "price", val)
                          }
                          placeholder={
                            currency === "INR" ? "e.g. 1234.50" : "e.g. 60000"
                          }
                          keyboardType="numeric"
                          className="bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900"
                        />
                      </View>
                      <View className="flex-1 min-w-[130px]">
                        <Text className="text-xs font-semibold text-slate-700 mb-1">
                          Due date (YYYY-MM-DD)
                        </Text>
                        <TextInput
                          value={m.due_date}
                          onChangeText={(val) =>
                            updateMilestone(idx, "due_date", val)
                          }
                          placeholder="2026-12-15"
                          className="bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900"
                        />
                      </View>
                    </View>

                    {/* Evidence */}
                    {m.evidence && m.evidence.length > 0 && (
                      <Text className="text-xs text-slate-500 italic mt-0.5">
                        From the chat: {m.evidence.join("; ")}
                      </Text>
                    )}

                    {/* Per-milestone Clarity feedback */}
                    {clarityResult && (
                      <View className="bg-white border border-slate-200 rounded-lg p-3 mt-1 gap-2">
                        <View className="flex-row items-center justify-between">
                          <View className="flex-row items-center gap-2">
                            <Badge
                              status={clarityResult.passed ? "pass" : "fail"}
                              label={clarityResult.passed ? "Pass" : "Fail"}
                            />
                            <Text className="text-xs font-semibold text-slate-700">
                              Score: {clarityResult.score}
                            </Text>
                          </View>
                        </View>

                        {clarityResult.problems &&
                          clarityResult.problems.length > 0 && (
                            <View className="gap-1 mt-1">
                              {clarityResult.problems.map((prob, pIdx) => (
                                <Text
                                  key={pIdx}
                                  className="text-xs text-rose-700"
                                >
                                  • {prob}
                                </Text>
                              ))}
                            </View>
                          )}

                        {!clarityResult.passed &&
                          clarityResult.suggested_done_when &&
                          clarityResult.suggested_done_when.length > 0 && (
                            <View className="pt-2 border-t border-slate-100 items-start">
                              <Button
                                variant="secondary"
                                onPress={() =>
                                  handleApplySuggestion(
                                    idx,
                                    clarityResult.suggested_done_when
                                  )
                                }
                                title="Use the AI's suggestion"
                                className="py-1 px-3"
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

          <View className="mt-3">
            <Button
              variant="secondary"
              onPress={addMilestone}
              title="Add milestone"
            />
          </View>
        </View>
      </Card>

      {/* Step 3: Clarity Gate */}
      <Card className="mb-6">
        <H2 className="mb-2">Step 3: Clarity Gate</H2>
        <Muted className="mb-3">
          Check that every milestone deliverable is objective and checkable
          before locking into contract.
        </Muted>

        {isFormChangedSinceCheck && (
          <View className="bg-amber-50 border border-amber-200 rounded-lg p-3 mb-3">
            <Text className="text-xs font-semibold text-amber-800">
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

        {clarityError && <ErrorBox message={clarityError} className="mt-3" />}
      </Card>

      {/* Step 4: Create */}
      <Card className="mb-6">
        <H2 className="mb-2">Step 4: Create</H2>

        {createError && (
          <ErrorBox message={createError} className="mb-3">
            {createNeedsVerify ? (
              <View className="flex-row">
                <Button
                  variant="secondary"
                  onPress={() => router.push("/inbox")}
                  title="Open demo inbox"
                />
              </View>
            ) : null}
          </ErrorBox>
        )}

        <Text className="text-xs text-slate-500 mb-3">
          This deal goes to Kenji, the demo freelancer. Inviting a freelancer by
          email is not built yet.
        </Text>

        <Button
          variant="primary"
          onPress={handleCreateDeal}
          title="Create deal"
          loading={creating}
          disabled={creating || !canCreateDeal}
        />

        <Text className="text-xs text-slate-500 mt-2 text-center">
          The AI only drafts. You decide what goes into the contract.
        </Text>
      </Card>
    </Screen>
  );
}
