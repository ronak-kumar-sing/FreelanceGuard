import React, { useCallback, useState } from "react";
import { View } from "react-native";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import {
  Badge,
  Button,
  Card,
  ErrorBox,
  H1,
  IconButton,
  Input,
  Label,
  Loading,
  Muted,
  Screen,
  SectionTitle,
} from "../../components/ui";
import { Icon } from "@/components/icon";
import { MoneyPanel, type MoneySegment } from "@/components/money-panel";
import { useSession } from "../../lib/session";
import { api, ApiError } from "../../lib/api";
import {
  AgentDraftOut,
  AiDocumentOut,
  BalancesOut,
  DealDetailOut,
  EventOut,
  RescueRequestOut,
  SharedHandoverOut,
} from "../../lib/types";
import { formatDate, formatMoney, toMinorUnits } from "../../lib/format";
import { summarize } from "../../lib/summary";
import { DEMO_USERS, shortDemoName } from "../../lib/demo-users";
import { SubmitWork } from "../../components/submit-work";
import { SubmissionReport } from "../../components/submission-report";
import { ReviewActions } from "../../components/review-actions";
import { DraftsCard } from "../../components/drafts-card";
import { ChangeRequests } from "../../components/change-requests";
import { RulebookCheck } from "../../components/rulebook-check";
import { DealAssistant } from "../../components/deal-assistant";
import { DisputePanel } from "../../components/dispute-panel";
import { BreachNotice } from "../../components/breach-notice";
import { Text } from "@/components/reusables/text";
import { colors } from "@/lib/theme";
import { cn } from "@/lib/utils";

function doneWhenByPosition(content: Record<string, unknown>): string[][] {
  const raw = content.milestones;
  if (!Array.isArray(raw)) return [];
  return raw.map((item) => {
    if (item && typeof item === "object" && "done_when" in item) {
      const dw = (item as { done_when: unknown }).done_when;
      if (Array.isArray(dw)) {
        return dw.filter((x): x is string => typeof x === "string");
      }
    }
    return [];
  });
}

function extractHandoverText(
  item: unknown,
  field: "title" | "filename" | "text"
): string {
  if (typeof item === "string") return item;
  if (item && typeof item === "object") {
    const obj = item as Record<string, unknown>;
    if (typeof obj[field] === "string") return obj[field] as string;
    if (typeof obj.title === "string") return obj.title;
    if (typeof obj.filename === "string") return obj.filename;
    if (typeof obj.text === "string") return obj.text;
  }
  return "";
}

function extractAgreedItem(item: unknown): {
  position?: number;
  title: string;
  doneWhen: string[];
} {
  if (typeof item === "string") {
    return { title: item, doneWhen: [] };
  }
  if (item && typeof item === "object") {
    const obj = item as Record<string, unknown>;
    const title =
      typeof obj.title === "string"
        ? obj.title
        : typeof obj.text === "string"
        ? obj.text
        : "";
    const position =
      typeof obj.position === "number" ? obj.position : undefined;
    const doneWhen: string[] = [];
    if (Array.isArray(obj.done_when)) {
      for (const dw of obj.done_when) {
        if (typeof dw === "string") doneWhen.push(dw);
      }
    }
    return { position, title, doneWhen };
  }
  return { title: "", doneWhen: [] };
}

export default function DealDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { user, config } = useSession();

  const [deal, setDeal] = useState<DealDetailOut | null>(null);
  const [balances, setBalances] = useState<BalancesOut | null>(null);
  const [verify, setVerify] = useState<Record<string, boolean> | null>(null);
  const [events, setEvents] = useState<EventOut[] | null>(null);
  const [rescue, setRescue] = useState<RescueRequestOut | null>(null);
  const [rescueError, setRescueError] = useState<string | null>(null);
  const [handover, setHandover] = useState<SharedHandoverOut | null>(null);
  const [handoverError, setHandoverError] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<AgentDraftOut[] | null>(null);
  const [documents, setDocuments] = useState<AiDocumentOut[] | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Contract accept state
  const [acceptingContract, setAcceptingContract] = useState(false);
  const [contractError, setContractError] = useState<string | null>(null);

  // Money top-up state
  const [toppingUp, setToppingUp] = useState(false);
  const [topUpAmount, setTopUpAmount] = useState("");
  const [topUpError, setTopUpError] = useState<string | null>(null);

  // Milestone action state
  const [actingMilestoneId, setActingMilestoneId] = useState<string | null>(
    null
  );
  const [confirmDisputeMilestoneId, setConfirmDisputeMilestoneId] = useState<
    string | null
  >(null);
  const [disputingMilestoneId, setDisputingMilestoneId] = useState<
    string | null
  >(null);
  const [confirmCancelMilestoneId, setConfirmCancelMilestoneId] = useState<
    string | null
  >(null);
  const [milestoneErrors, setMilestoneErrors] = useState<
    Record<string, string>
  >({});

  // Event log toggle
  const [showEventLog, setShowEventLog] = useState(false);

  // Assistant runs refresh trigger after draft decisions
  const [assistantRefreshKey, setAssistantRefreshKey] = useState(0);

  const loadDealData = useCallback(
    async (isRefresh = false) => {
      if (!id || !user) return;
      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);
      setRescueError(null);
      setHandoverError(null);

      try {
        const [
          dealRes,
          balancesRes,
          verifyRes,
          eventsRes,
          rescueResult,
          handoverResult,
          draftsResult,
          documentsResult,
        ] = await Promise.all([
          api<DealDetailOut>(`/deals/${id}`),
          api<BalancesOut>(`/deals/${id}/balances`),
          api<Record<string, boolean>>(`/deals/${id}/events/verify`),
          api<EventOut[]>(`/deals/${id}/events`),
          api<RescueRequestOut>(`/deals/${id}/rescue`)
            .then((res): [RescueRequestOut | null, string | null] => [
              res,
              null,
            ])
            .catch((err: unknown): [RescueRequestOut | null, string | null] => {
              if (err instanceof ApiError && err.status === 404) {
                return [null, null];
              }
              if (err instanceof ApiError) {
                return [null, err.message];
              }
              if (err instanceof Error) {
                return [null, err.message];
              }
              return [null, "Failed to load rescue state."];
            }),
          api<SharedHandoverOut>(`/deals/${id}/handover`)
            .then((res): [SharedHandoverOut | null, string | null] => [
              res,
              null,
            ])
            .catch((err: unknown): [SharedHandoverOut | null, string | null] => {
              if (
                err instanceof ApiError &&
                (err.status === 404 || err.status === 403)
              ) {
                return [null, null];
              }
              if (err instanceof ApiError) {
                return [null, err.message];
              }
              if (err instanceof Error) {
                return [null, err.message];
              }
              return [null, "Failed to load handover details."];
            }),
          api<AgentDraftOut[]>(`/deals/${id}/drafts`)
            .then((res): [AgentDraftOut[] | null, string | null] => [res, null])
            .catch((err: unknown): [AgentDraftOut[] | null, string | null] => {
              if (
                err instanceof ApiError &&
                (err.status === 404 || err.status === 403)
              ) {
                return [null, null];
              }
              if (err instanceof ApiError) {
                return [null, err.message];
              }
              if (err instanceof Error) {
                return [null, err.message];
              }
              return [null, "Failed to load drafts."];
            }),
          api<AiDocumentOut[]>(`/deals/${id}/documents`)
            .then((res): [AiDocumentOut[] | null, string | null] => [res, null])
            .catch((): [AiDocumentOut[] | null, string | null] => [null, null]),
        ]);

        setDeal(dealRes);
        setBalances(balancesRes);
        setVerify(verifyRes);
        setEvents(eventsRes);
        setRescue(rescueResult[0]);
        setRescueError(rescueResult[1]);
        setHandover(handoverResult[0]);
        setHandoverError(handoverResult[1]);
        setDrafts(draftsResult[0]);
        setDocuments(documentsResult[0]);
      } catch (err: unknown) {
        if (err instanceof ApiError) {
          setError(err.message);
        } else if (err instanceof Error) {
          setError(err.message);
        } else {
          setError("Failed to load deal details.");
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [id, user?.id]
  );

  useFocusEffect(
    useCallback(() => {
      loadDealData();
    }, [loadDealData])
  );

  if (loading && !deal) {
    return (
      <Screen>
        <Loading message="Loading deal details..." />
      </Screen>
    );
  }

  if (error && !deal) {
    return (
      <Screen>
        <View className="mb-4">
          <Button
            variant="secondary"
            onPress={() => loadDealData(true)}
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

  const role =
    deal.client_id === user.id
      ? "client"
      : deal.freelancer_id === user.id
      ? "freelancer"
      : "viewer";

  const roleLabel =
    user.isAdmin || user.roleLabel === "Admin"
      ? "Admin"
      : role === "client"
      ? "You are the client"
      : role === "freelancer"
      ? "You are the freelancer"
      : "Viewer";

  const isLocked = deal.locked_version_number !== null;

  const todayStr = new Date().toISOString().slice(0, 10);
  const overdueMilestone =
    isLocked && deal.milestones
      ? deal.milestones.find(
          (m) =>
            // A ghosted milestone (marked by the daily timer) can be rescued too.
            m.status === "ghosted" ||
            ((m.status === "funded" || m.status === "revision") &&
              m.due_date < todayStr)
        )
      : null;

  const hasFundByTransfer = events
    ? events.some((evt) => evt.event_type === "milestone_fund_by_transfer")
    : false;

  const doneWhenList = deal.latest_version?.content
    ? doneWhenByPosition(deal.latest_version.content)
    : [];

  const totalEscrow = balances
    ? Object.values(balances.escrow || {}).reduce(
        (acc, curr) => acc + curr,
        0
      )
    : 0;

  const isVerified =
    verify !== null &&
    Object.keys(verify).length > 0 &&
    Object.values(verify).every((val) => val === true);

  const eventCount = events ? events.length : 0;
  const sortedEvents = events ? [...events].sort((a, b) => b.seq - a.seq) : [];

  const demoFreelancer = config?.demo_users?.find(
    (u) => u.id === deal.freelancer_id
  );
  const freelancerName = demoFreelancer
    ? shortDemoName(demoFreelancer.display_name, demoFreelancer.role_label)
    : DEMO_USERS.find((u) => u.id === deal.freelancer_id)?.name ?? "Kenji";

  // Contract accept button visibility
  const canAcceptContract =
    !isLocked &&
    ((role === "freelancer" && !deal.latest_version.freelancer_accepted_at) ||
      (role === "client" && !deal.latest_version.client_accepted_at));

  const handleAcceptContract = async () => {
    if (!canAcceptContract || acceptingContract) return;
    setAcceptingContract(true);
    setContractError(null);

    try {
      await api<DealDetailOut>(
        `/deals/${id}/versions/${deal.latest_version.number}/accept`,
        {
          method: "POST",
          json: { content_hash: deal.latest_version.content_hash },
        }
      );
      await loadDealData(true);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setContractError(err.message);
      } else if (err instanceof Error) {
        setContractError(err.message);
      } else {
        setContractError("Failed to accept contract version.");
      }
    } finally {
      setAcceptingContract(false);
    }
  };

  const handleTopUp = async () => {
    const minorUnits = toMinorUnits(topUpAmount, deal.currency);
    if (minorUnits === null || minorUnits <= 0 || toppingUp) return;
    setToppingUp(true);
    setTopUpError(null);

    try {
      await api<BalancesOut>(`/deals/${id}/top-up`, {
        method: "POST",
        json: { amount: minorUnits },
      });
      setTopUpAmount("");
      await loadDealData(true);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setTopUpError(err.message);
      } else if (err instanceof Error) {
        setTopUpError(err.message);
      } else {
        setTopUpError("Failed to add money.");
      }
    } finally {
      setToppingUp(false);
    }
  };

  const handleFundMilestone = async (milestoneId: string) => {
    if (actingMilestoneId || disputingMilestoneId) return;
    setActingMilestoneId(milestoneId);
    setMilestoneErrors((prev) => ({ ...prev, [milestoneId]: "" }));

    try {
      await api<DealDetailOut>(
        `/deals/${id}/milestones/${milestoneId}/actions`,
        {
          method: "POST",
          json: { action: "fund" },
        }
      );
      await loadDealData(true);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setMilestoneErrors((prev) => ({
          ...prev,
          [milestoneId]: err.message,
        }));
      } else if (err instanceof Error) {
        setMilestoneErrors((prev) => ({
          ...prev,
          [milestoneId]: err.message,
        }));
      } else {
        setMilestoneErrors((prev) => ({
          ...prev,
          [milestoneId]: "Failed to fund milestone.",
        }));
      }
    } finally {
      setActingMilestoneId(null);
    }
  };

  const handleGhostedChoice = async (
    milestoneId: string,
    action: "extend" | "cancel_refund"
  ) => {
    if (actingMilestoneId || disputingMilestoneId) return;
    setActingMilestoneId(milestoneId);
    setMilestoneErrors((prev) => ({ ...prev, [milestoneId]: "" }));

    try {
      await api<DealDetailOut>(
        `/deals/${id}/milestones/${milestoneId}/actions`,
        { method: "POST", json: { action } }
      );
      setConfirmCancelMilestoneId(null);
      await loadDealData(true);
    } catch (err: unknown) {
      setMilestoneErrors((prev) => ({
        ...prev,
        [milestoneId]:
          err instanceof Error ? err.message : "Failed to update milestone.",
      }));
    } finally {
      setActingMilestoneId(null);
    }
  };

  const handleOpenDispute = async (milestoneId: string) => {
    if (disputingMilestoneId || actingMilestoneId) return;
    setDisputingMilestoneId(milestoneId);
    setMilestoneErrors((prev) => ({ ...prev, [milestoneId]: "" }));

    try {
      await api<DealDetailOut>(
        `/deals/${id}/milestones/${milestoneId}/actions`,
        {
          method: "POST",
          json: { action: "open_dispute" },
        }
      );
      setConfirmDisputeMilestoneId(null);
      await loadDealData(true);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setMilestoneErrors((prev) => ({
          ...prev,
          [milestoneId]: err.message,
        }));
      } else if (err instanceof Error) {
        setMilestoneErrors((prev) => ({
          ...prev,
          [milestoneId]: err.message,
        }));
      } else {
        setMilestoneErrors((prev) => ({
          ...prev,
          [milestoneId]: "Failed to open dispute.",
        }));
      }
    } finally {
      setDisputingMilestoneId(null);
    }
  };

  const topUpLabel =
    deal.currency === "INR" ? "Amount (₹)" : "Amount (¥, whole yen)";

  const dealSummary = summarize([deal], user.id)[0];

  const moneySegments: MoneySegment[] = [
    {
      key: "paid",
      label: "Paid",
      value: dealSummary.paidValue,
      text: formatMoney(dealSummary.paidValue, deal.currency),
      tone: "paid",
    },
    {
      key: "escrow",
      label: "In escrow",
      value: dealSummary.escrowValue,
      text: formatMoney(dealSummary.escrowValue, deal.currency),
      tone: "escrow",
    },
    {
      key: "open",
      label: "Not funded",
      value: dealSummary.notFundedValue,
      text: formatMoney(dealSummary.notFundedValue, deal.currency),
      tone: "open",
    },
  ];

  return (
    <Screen>
      {/* Title block (no card) */}
      <View className="flex-row items-start justify-between gap-3 mb-6">
        <View className="flex-1 min-w-0 gap-2">
          <H1>{deal.title}</H1>
          <View className="flex-row flex-wrap items-center gap-2">
            <Badge status={deal.status} />
            <Text className="text-sm text-muted-foreground">
              {deal.country} · {deal.currency} · {roleLabel}
            </Text>
          </View>
        </View>
        <IconButton
          icon="refresh"
          label="Refresh"
          onPress={() => loadDealData(true)}
          loading={refreshing}
          className="shrink-0"
        />
      </View>

      {error && <ErrorBox message={error} className="mb-6" />}

      {/* Money panel + top-up + transfer notice */}
      {balances && (
        <View className="gap-3 mb-6">
          <MoneyPanel
            label="Held in escrow"
            amount={formatMoney(totalEscrow, balances.currency)}
            segments={moneySegments}
            note="Simulated ledger: no real money moves."
          />

          {/* Each side sees only its own wallet; the admin sees both. */}
          <View className="gap-1.5">
            <View className="flex-row flex-wrap gap-6">
              {balances.client_wallet !== null && (
                <View>
                  <Text className="text-xs text-muted-foreground">
                    {role === "client" ? "Your wallet" : "Client wallet"}
                  </Text>
                  <Text
                    className="text-sm font-semibold text-foreground mt-0.5"
                    style={{ fontVariant: ["tabular-nums"] }}
                  >
                    {formatMoney(balances.client_wallet, balances.currency)}
                  </Text>
                </View>
              )}
              {balances.freelancer_wallet !== null && (
                <View>
                  <Text className="text-xs text-muted-foreground">
                    {role === "freelancer" ? "Your wallet" : "Freelancer wallet"}
                  </Text>
                  <Text
                    className="text-sm font-semibold text-foreground mt-0.5"
                    style={{ fontVariant: ["tabular-nums"] }}
                  >
                    {formatMoney(balances.freelancer_wallet, balances.currency)}
                  </Text>
                </View>
              )}
            </View>
            <Text className="text-xs text-muted-foreground">
              A wallet covers all of a person's {balances.currency} deals.
            </Text>
          </View>

          {role === "client" && isLocked && (
            <View className="gap-2 pt-1">
              <Label className="text-xs font-semibold text-foreground">
                {topUpLabel}
              </Label>
              <View className="flex-row flex-wrap items-center gap-2">
                <Input
                  value={topUpAmount}
                  onChangeText={setTopUpAmount}
                  placeholder={
                    deal.currency === "INR" ? "e.g. 5000.00" : "e.g. 50000"
                  }
                  keyboardType="numeric"
                  accessibilityLabel={topUpLabel}
                  className="h-12 sm:h-12 rounded-xl shadow-none bg-card flex-1 min-w-[140px]"
                />
                <Button
                  variant="primary"
                  onPress={handleTopUp}
                  loading={toppingUp}
                  disabled={
                    toppingUp ||
                    toMinorUnits(topUpAmount, deal.currency) === null ||
                    toMinorUnits(topUpAmount, deal.currency)! <= 0
                  }
                  title="Add money (simulated)"
                />
              </View>
            </View>
          )}

          {topUpError && <ErrorBox message={topUpError} />}

          {hasFundByTransfer && (
            <View className="bg-accent border border-primary/20 rounded-xl p-3 flex-row items-center gap-2">
              <Icon name="swap" size={16} color={colors.primary} />
              <Text className="text-xs font-medium text-primary flex-1 min-w-0">
                Escrow moved from the original deal (simulated transfer).
              </Text>
            </View>
          )}
        </View>
      )}

      {/* Contract card */}
      <Card className="mb-6 gap-3">
        <View className="flex-row items-center justify-between gap-3">
          <Text className="text-base font-semibold text-foreground flex-1 min-w-0">
            Contract version {deal.latest_version.number}
          </Text>
          {isLocked && (
            <Badge status="locked" label="Locked" className="shrink-0" />
          )}
        </View>

        <View className="flex-row flex-wrap items-start gap-6 py-3 border-t border-b border-border">
          <View>
            <Muted className="text-xs">Total</Muted>
            <Text
              className="text-sm font-bold text-foreground mt-0.5"
              style={{ fontVariant: ["tabular-nums"] }}
            >
              {formatMoney(deal.total_price, deal.currency)}
            </Text>
          </View>
          <View>
            <Muted className="text-xs">Locked version</Muted>
            <Text className="text-sm font-semibold text-foreground mt-0.5">
              {isLocked ? `v${deal.locked_version_number}` : "Not locked yet"}
            </Text>
          </View>
          <View>
            <Muted className="text-xs">Client accepted</Muted>
            <Text className="text-sm font-semibold text-foreground mt-0.5">
              {deal.latest_version.client_accepted_at
                ? formatDate(deal.latest_version.client_accepted_at)
                : "—"}
            </Text>
          </View>
          <View>
            <Muted className="text-xs">Freelancer accepted</Muted>
            <Text className="text-sm font-semibold text-foreground mt-0.5">
              {deal.latest_version.freelancer_accepted_at
                ? formatDate(deal.latest_version.freelancer_accepted_at)
                : "—"}
            </Text>
          </View>
        </View>

        <Text className="font-mono text-xs text-muted-foreground">
          Hash: {deal.latest_version.content_hash.slice(0, 12)}
        </Text>

        {contractError && <ErrorBox message={contractError} />}

        {canAcceptContract && (
          <Button
            variant="primary"
            onPress={handleAcceptContract}
            loading={acceptingContract}
            disabled={acceptingContract}
            title={`Accept contract v${deal.latest_version.number}`}
          />
        )}

        <Text className="text-xs text-muted-foreground">
          Accepting locks the contract. After the lock, nobody can change it
          without a new version.
        </Text>
      </Card>

      {/* Drafts card (waiting for approval) */}
      <DraftsCard
        dealId={deal.id}
        userId={user.id}
        drafts={drafts}
        documents={documents}
        onDecided={() => {
          setAssistantRefreshKey((k) => k + 1);
          return loadDealData(true);
        }}
      />

      {/* Handover card on a rescued deal */}
      {(handover || handoverError) && (
        <Card className="mb-6 gap-3">
          <View className="gap-1">
            <SectionTitle title="Handover from the previous freelancer" />
            <Text className="text-xs text-muted-foreground">
              Only work from paid milestones is shared (contract clause 7).
            </Text>
          </View>

          {handoverError && <ErrorBox message={handoverError} />}

          {handover && (
            <View className="gap-4">
              {/* Summary */}
              {handover.summary && handover.summary.length > 0 && (
                <View className="border-t border-border pt-3 gap-1.5">
                  <Text className="text-xs font-semibold text-foreground">
                    Summary
                  </Text>
                  {handover.summary.map((item, idx) => {
                    const text = extractHandoverText(item, "text");
                    return text ? (
                      <View key={idx} className="flex-row items-start gap-2">
                        <View className="w-1.5 h-1.5 rounded-full bg-muted-foreground mt-1.5 shrink-0" />
                        <Text className="text-xs text-foreground flex-1 min-w-0 leading-relaxed">
                          {text}
                        </Text>
                      </View>
                    ) : null;
                  })}
                </View>
              )}

              {/* Agreed */}
              {handover.agreed && handover.agreed.length > 0 && (
                <View className="border-t border-border pt-3 gap-2">
                  <Text className="text-xs font-semibold text-foreground">
                    Agreed milestones
                  </Text>
                  {handover.agreed.map((item, idx) => {
                    const { position, title, doneWhen } =
                      extractAgreedItem(item);
                    return (
                      <View key={idx} className="gap-1">
                        <Text className="text-xs font-semibold text-foreground">
                          {position ? `Milestone ${position}: ` : ""}
                          {title}
                        </Text>
                        {doneWhen.map((dw, dIdx) => (
                          <View
                            key={dIdx}
                            className="flex-row items-start gap-2 pl-2"
                          >
                            <View className="w-1.5 h-1.5 rounded-full bg-muted-foreground mt-1.5 shrink-0" />
                            <Text className="text-xs text-muted-foreground flex-1 min-w-0">
                              {dw}
                            </Text>
                          </View>
                        ))}
                      </View>
                    );
                  })}
                </View>
              )}

              {/* Files shared */}
              {handover.files_shared && handover.files_shared.length > 0 && (
                <View className="border-t border-border pt-3 gap-2">
                  <Text className="text-xs font-semibold text-foreground">
                    Shared files
                  </Text>
                  <View className="gap-1.5">
                    {handover.files_shared.map((item, idx) => {
                      const fname = extractHandoverText(item, "filename");
                      return (
                        <View
                          key={idx}
                          className="flex-row items-center gap-2"
                        >
                          <Icon
                            name="document"
                            size={16}
                            color={colors.mutedForeground}
                          />
                          <Text className="text-xs font-medium text-foreground flex-1 min-w-0">
                            {fname || "Shared file"}
                          </Text>
                        </View>
                      );
                    })}
                  </View>
                </View>
              )}

              {/* Links shared */}
              {handover.links_shared && handover.links_shared.length > 0 && (
                <View className="border-t border-border pt-3 gap-2">
                  <Text className="text-xs font-semibold text-foreground">
                    Shared links
                  </Text>
                  <View className="gap-1.5">
                    {handover.links_shared.map((item, idx) => {
                      const link = extractHandoverText(item, "text");
                      return (
                        <View
                          key={idx}
                          className="flex-row items-center gap-2"
                        >
                          <Icon name="link" size={16} color={colors.primary} />
                          <Text className="text-xs font-medium text-primary flex-1 min-w-0">
                            {link}
                          </Text>
                        </View>
                      );
                    })}
                  </View>
                </View>
              )}
            </View>
          )}
        </Card>
      )}

      {/* Rescue card (only for client) */}
      {role === "client" && (rescue || overdueMilestone || rescueError) && (
        <Card
          className={cn(
            "mb-6",
            !rescue &&
              overdueMilestone &&
              "bg-destructive-soft border-destructive/20"
          )}
        >
          {rescue ? (
            <View className="gap-3">
              <View className="flex-row items-center justify-between gap-3">
                <View className="flex-1 min-w-0">
                  <SectionTitle title="Rescue" />
                  <Muted className="mt-0.5">Replacement freelancer search</Muted>
                </View>
                <Badge status={rescue.status} className="shrink-0" />
              </View>
              {rescueError && <ErrorBox message={rescueError} />}
              <Button
                variant="primary"
                onPress={() => router.push(`/rescue/${deal.id}`)}
                title="Open rescue"
              />
            </View>
          ) : overdueMilestone ? (
            <View className="gap-3">
              <View className="flex-row items-start gap-2">
                <Icon name="warning" size={18} color={colors.destructive} />
                <Text className="text-sm font-semibold text-destructive flex-1 min-w-0">
                  Milestone {overdueMilestone.position} is overdue with no word
                  from the freelancer.
                </Text>
              </View>
              {rescueError && <ErrorBox message={rescueError} />}
              <Button
                variant="danger"
                onPress={() => router.push(`/rescue/${deal.id}`)}
                title="Freelancer not responding? Start a rescue"
              />
            </View>
          ) : (
            <View className="gap-2">
              <SectionTitle title="Rescue" />
              {rescueError && <ErrorBox message={rescueError} />}
            </View>
          )}
        </Card>
      )}

      {/* Milestones as a timeline */}
      <View className="mb-6">
        <SectionTitle title="Milestones" className="mb-3" />
        {deal.milestones.length === 0 ? (
          <Card>
            <Muted>No milestones yet.</Muted>
          </Card>
        ) : (
          <View>
            {deal.milestones.map((m, index) => {
              const isLast = index === deal.milestones.length - 1;
              const isPaid = m.status === "paid";
              const isInProgress =
                m.status === "funded" ||
                m.status === "submitted" ||
                m.status === "revision";
              const isAlert =
                m.status === "disputed" || m.status === "ghosted";

              const doneWhen = doneWhenList[m.position - 1] ?? [];
              const milestoneError = milestoneErrors[m.id];
              const showReport =
                m.status === "submitted" ||
                m.status === "revision" ||
                m.status === "paid";
              const canOpenDispute =
                (role === "client" || role === "freelancer") &&
                (m.status === "funded" ||
                  m.status === "submitted" ||
                  m.status === "revision" ||
                  m.status === "ghosted");
              const isDisputeConfirmOpen = confirmDisputeMilestoneId === m.id;
              const hasVisibleBreachNotice = (documents ?? []).some(
                (d) =>
                  d.kind === "breach_notice" &&
                  d.milestone_id === m.id &&
                  (role === "client" || d.status === "sent")
              );
              const canDraftBreachNotice =
                role === "client" &&
                isLocked &&
                (((m.status === "funded" || m.status === "revision") &&
                  Boolean(m.due_date) &&
                  m.due_date < todayStr) ||
                  m.status === "ghosted");
              const showBreachNotice =
                canDraftBreachNotice || hasVisibleBreachNotice;

              return (
                <View
                  key={m.id}
                  className={cn(
                    "flex-row items-stretch gap-3",
                    !isLast && "pb-3"
                  )}
                >
                  {/* Timeline rail */}
                  <View className="w-7 items-center">
                    {isPaid ? (
                      <View className="h-7 w-7 rounded-full bg-success-soft items-center justify-center shrink-0">
                        <Icon name="check" size={16} color={colors.success} />
                      </View>
                    ) : (
                      <View
                        className={cn(
                          "h-7 w-7 rounded-full items-center justify-center border shrink-0",
                          isInProgress
                            ? "bg-brass-soft border-brass/30"
                            : isAlert
                            ? "bg-destructive-soft border-destructive/30"
                            : "bg-card border-border"
                        )}
                      >
                        <Text
                          className={cn(
                            "text-xs font-bold",
                            isInProgress
                              ? "text-brass"
                              : isAlert
                              ? "text-destructive"
                              : "text-foreground"
                          )}
                          style={{ fontVariant: ["tabular-nums"] }}
                        >
                          {m.position}
                        </Text>
                      </View>
                    )}
                    {!isLast && (
                      <View className="w-0.5 flex-1 bg-border mt-1.5" />
                    )}
                  </View>

                  {/* Milestone card */}
                  <Card className="flex-1 min-w-0">
                    <View className="flex-row items-start justify-between gap-2 mb-1.5">
                      <Text className="text-base font-semibold text-foreground flex-1 min-w-0">
                        {m.title}
                      </Text>
                      <Badge status={m.status} className="shrink-0" />
                    </View>

                    <View className="flex-row flex-wrap items-center gap-x-4 gap-y-1">
                      <Text
                        className="text-sm font-semibold text-foreground"
                        style={{ fontVariant: ["tabular-nums"] }}
                      >
                        {formatMoney(m.price, deal.currency)}
                      </Text>
                      {m.due_date ? (
                        <Text className="text-xs text-muted-foreground">
                          Due {formatDate(m.due_date)}
                        </Text>
                      ) : null}
                    </View>

                    {doneWhen.length > 0 && (
                      <View className="mt-3 gap-1">
                        <Text className="text-xs font-semibold text-foreground">
                          Done when:
                        </Text>
                        {doneWhen.map((bullet, idx) => (
                          <View
                            key={idx}
                            className="flex-row items-start gap-2"
                          >
                            <View className="w-1.5 h-1.5 rounded-full bg-muted-foreground mt-1.5 shrink-0" />
                            <Text className="text-sm text-muted-foreground flex-1 min-w-0 leading-snug">
                              {bullet}
                            </Text>
                          </View>
                        ))}
                      </View>
                    )}

                    {/* AI Submission Check report: shown when submitted, revision, or paid */}
                    {showReport && (
                      <View className="border-t border-border pt-4 mt-4">
                        <SubmissionReport
                          dealId={deal.id}
                          milestoneId={m.id}
                          milestoneStatus={m.status}
                          userRole={role}
                          onReloadDeal={() => loadDealData(true)}
                        />
                      </View>
                    )}

                    {/* Breach Notice (Clause 6): client draft/send or sent notice */}
                    {showBreachNotice && (
                      <View className="border-t border-border pt-4 mt-4">
                        <BreachNotice
                          dealId={deal.id}
                          milestoneId={m.id}
                          milestoneStatus={m.status}
                          dueDate={m.due_date}
                          userRole={role}
                          isLocked={isLocked}
                          documents={documents}
                          onReloadDeal={() => loadDealData(true)}
                        />
                      </View>
                    )}

                    {/* Dispute panel: shown when disputed */}
                    {m.status === "disputed" && (
                      <View className="border-t border-border pt-4 mt-4">
                        <DisputePanel
                          dealId={deal.id}
                          milestoneId={m.id}
                          onReloadDeal={() => loadDealData(true)}
                        />
                      </View>
                    )}

                    {/* Milestone actions */}
                    <View className="border-t border-border pt-4 mt-4">
                      {role === "client" && isLocked && m.status === "draft" ? (
                        <View className="flex-row items-center justify-between flex-wrap gap-2">
                          <Button
                            variant="primary"
                            onPress={() => handleFundMilestone(m.id)}
                            loading={actingMilestoneId === m.id}
                            disabled={
                              actingMilestoneId !== null ||
                              disputingMilestoneId !== null
                            }
                            title="Fund milestone"
                          />
                        </View>
                      ) : role === "client" && m.status === "submitted" ? (
                        /* M9-03: review */
                        <ReviewActions
                          dealId={deal.id}
                          milestoneId={m.id}
                          freelancerName={freelancerName}
                          onSuccess={() => loadDealData(true)}
                        />
                      ) : role === "client" && m.status === "ghosted" ? (
                        /* The freelancer went silent: the client chooses. */
                        <View className="gap-3">
                          <Muted className="text-xs">
                            No work and no reply. Your money is still in escrow.
                            You can give more time, take the money back, or move
                            the work with AI Rescue. More time restarts the
                            grace period.
                          </Muted>
                          {confirmCancelMilestoneId !== m.id ? (
                            <View className="flex-row flex-wrap items-center gap-2">
                              <Button
                                variant="primary"
                                size="sm"
                                onPress={() => {
                                  void handleGhostedChoice(m.id, "extend");
                                }}
                                loading={actingMilestoneId === m.id}
                                disabled={
                                  actingMilestoneId !== null ||
                                  disputingMilestoneId !== null
                                }
                                title="Give more time"
                              />
                              <Button
                                variant="secondary"
                                size="sm"
                                onPress={() => setConfirmCancelMilestoneId(m.id)}
                                disabled={
                                  actingMilestoneId !== null ||
                                  disputingMilestoneId !== null
                                }
                                title="Cancel and get money back"
                              />
                            </View>
                          ) : (
                            <View className="bg-destructive-soft border border-destructive/20 rounded-xl p-3 gap-2.5">
                              <Text className="text-xs font-medium text-destructive">
                                This ends the milestone and returns the money to
                                your wallet. You cannot undo it.
                              </Text>
                              <View className="flex-row flex-wrap items-center gap-2">
                                <Button
                                  variant="secondary"
                                  size="sm"
                                  onPress={() => setConfirmCancelMilestoneId(null)}
                                  disabled={actingMilestoneId !== null}
                                  title="Keep milestone"
                                />
                                <Button
                                  variant="danger"
                                  size="sm"
                                  onPress={() => {
                                    void handleGhostedChoice(
                                      m.id,
                                      "cancel_refund"
                                    );
                                  }}
                                  loading={actingMilestoneId === m.id}
                                  disabled={actingMilestoneId !== null}
                                  title="Yes, cancel milestone"
                                />
                              </View>
                            </View>
                          )}
                        </View>
                      ) : role === "freelancer" &&
                        (m.status === "funded" || m.status === "revision") ? (
                        /* M9-03: submit */
                        <SubmitWork
                          dealId={deal.id}
                          milestoneId={m.id}
                          onSuccess={() => loadDealData(true)}
                        />
                      ) : (
                        <Muted className="text-xs">
                          {m.status === "draft"
                            ? isLocked
                              ? "Waiting for the client to fund"
                              : "Waiting for contract acceptance"
                            : m.status === "submitted"
                            ? "Waiting for client review"
                            : m.status === "funded" || m.status === "revision"
                            ? `Waiting for ${freelancerName} to submit`
                            : m.status === "paid"
                            ? "Milestone completed"
                            : m.status === "disputed"
                            ? "Milestone in dispute"
                            : m.status === "ghosted"
                            ? "Milestone marked as ghosted"
                            : m.status === "refunded"
                            ? "Milestone refunded"
                            : m.status === "transferred"
                            ? "Milestone transferred"
                            : ""}
                        </Muted>
                      )}

                      {canOpenDispute && (
                        <View className="mt-3">
                          {!isDisputeConfirmOpen ? (
                            <View className="items-start">
                              <Button
                                variant="ghost"
                                size="sm"
                                onPress={() =>
                                  setConfirmDisputeMilestoneId(m.id)
                                }
                                disabled={
                                  disputingMilestoneId !== null ||
                                  actingMilestoneId !== null
                                }
                                accessibilityLabel="Open a dispute"
                                className="-ml-3 self-start"
                              >
                                <Text className="text-sm font-semibold text-destructive">
                                  Open a dispute
                                </Text>
                              </Button>
                            </View>
                          ) : (
                            <View className="bg-destructive-soft border border-destructive/20 rounded-xl p-3 gap-2.5">
                              <Text className="text-xs font-medium text-destructive">
                                A neutral admin will decide. Money stays in
                                escrow until then.
                              </Text>
                              <View className="flex-row flex-wrap items-center gap-2">
                                <Button
                                  variant="secondary"
                                  size="sm"
                                  onPress={() =>
                                    setConfirmDisputeMilestoneId(null)
                                  }
                                  disabled={disputingMilestoneId !== null}
                                  title="Cancel"
                                />
                                <Button
                                  variant="danger"
                                  size="sm"
                                  onPress={() => {
                                    void handleOpenDispute(m.id);
                                  }}
                                  loading={disputingMilestoneId === m.id}
                                  disabled={
                                    disputingMilestoneId !== null ||
                                    actingMilestoneId !== null
                                  }
                                  title="Confirm"
                                />
                              </View>
                            </View>
                          )}
                        </View>
                      )}

                      {milestoneError ? (
                        <ErrorBox message={milestoneError} className="mt-2" />
                      ) : null}
                    </View>
                  </Card>
                </View>
              );
            })}
          </View>
        )}
      </View>

      {/* Deal tools */}
      <View className="mb-6 gap-4">
        <SectionTitle title="Deal tools" />
        <RulebookCheck dealId={deal.id} />
        {deal.status === "locked" && (
          <>
            <ChangeRequests
              dealId={deal.id}
              milestones={deal.milestones}
              userRole={role}
              isLocked={deal.status === "locked"}
              onChanged={() => loadDealData(true)}
            />
            <DealAssistant
              dealId={deal.id}
              userRole={role}
              refreshKey={assistantRefreshKey}
              onChanged={() => loadDealData(true)}
            />
          </>
        )}
      </View>

      {/* Trust card */}
      <Card className="mb-4">
        <SectionTitle title="Trust" className="mb-3" />
        <View className="flex-row items-center justify-between flex-wrap gap-3">
          <View className="flex-row items-center gap-2">
            {isVerified ? (
              <View className="flex-row items-center gap-1.5">
                <Icon name="verified" size={18} color={colors.success} />
                <Text className="text-sm font-semibold text-success">
                  Event log verified
                </Text>
              </View>
            ) : (
              <View className="flex-row items-center gap-1.5">
                <Icon name="warning" size={18} color={colors.destructive} />
                <Text className="text-sm font-semibold text-destructive">
                  Event log verification warning
                </Text>
              </View>
            )}
          </View>
          <Text
            className="text-xs text-muted-foreground"
            style={{ fontVariant: ["tabular-nums"] }}
          >
            {eventCount} {eventCount === 1 ? "event" : "events"} in audit chain
          </Text>
        </View>

        {/* M9-03: Event log toggle */}
        <View className="mt-4 pt-4 border-t border-border">
          <View className="flex-row items-center justify-between mb-2">
            <Button
              variant="secondary"
              size="sm"
              onPress={() => setShowEventLog((prev) => !prev)}
              title={showEventLog ? "Hide event log" : "Show event log"}
            />
          </View>

          {showEventLog && (
            <View className="gap-2.5 mt-2">
              <Text className="text-sm font-semibold text-foreground">
                Event log (hash-chained: each event includes the hash of the one
                before)
              </Text>
              {sortedEvents.length === 0 ? (
                <Muted className="text-xs">No events yet.</Muted>
              ) : (
                <View className="border-t border-border">
                  {sortedEvents.map((evt) => (
                    <View
                      key={evt.seq}
                      className="py-2.5 border-b border-border gap-1"
                    >
                      <View className="flex-row items-center justify-between flex-wrap gap-2">
                        <View className="flex-row items-center gap-2 min-w-0 flex-1">
                          <Text
                            className="text-xs font-mono font-semibold text-muted-foreground"
                            style={{ fontVariant: ["tabular-nums"] }}
                          >
                            #{evt.seq}
                          </Text>
                          <Text className="text-xs font-semibold text-foreground flex-1 min-w-0">
                            {evt.event_type}
                          </Text>
                        </View>
                        <Text className="text-xs text-muted-foreground shrink-0">
                          {formatDate(evt.created_at)}
                        </Text>
                      </View>
                      <View className="flex-row flex-wrap items-center gap-4">
                        <Text className="text-xs font-mono text-muted-foreground">
                          hash:{" "}
                          <Text className="text-xs font-mono font-semibold text-foreground">
                            {evt.hash.slice(0, 10)}
                          </Text>
                        </Text>
                        <Text className="text-xs font-mono text-muted-foreground">
                          prev:{" "}
                          <Text className="text-xs font-mono font-semibold text-foreground">
                            {evt.prev_hash.slice(0, 10)}
                          </Text>
                        </Text>
                      </View>
                    </View>
                  ))}
                </View>
              )}
            </View>
          )}
        </View>
      </Card>
    </Screen>
  );
}
