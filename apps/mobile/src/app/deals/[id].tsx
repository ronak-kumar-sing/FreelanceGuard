import React, { useCallback, useState } from "react";
import { Text, TextInput, View } from "react-native";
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
  AgentDraftOut,
  AiDocumentOut,
  BalancesOut,
  DealDetailOut,
  EventOut,
  RescueRequestOut,
  SharedHandoverOut,
} from "../../lib/types";
import { formatDate, formatMoney, toMinorUnits } from "../../lib/format";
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
          <Text className="text-base text-slate-700">Deal not found.</Text>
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

  const lockedVersionText = isLocked
    ? `v${deal.locked_version_number}`
    : "Not locked yet";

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

  return (
    <Screen>
      <View className="flex-row items-center justify-between mb-6 flex-wrap gap-3">
        <H1>Deal</H1>
        <Button
          variant="secondary"
          onPress={() => loadDealData(true)}
          loading={refreshing}
          title="Refresh"
        />
      </View>

      {error && <ErrorBox message={error} className="mb-4" />}

      {/* Header card */}
      <Card className="mb-4">
        <View className="flex-row items-start justify-between gap-3 mb-3">
          <View className="flex-1">
            <Text className="text-xl font-bold text-slate-900 mb-1">
              {deal.title}
            </Text>
            <Muted>
              {deal.country} · {deal.currency}
            </Muted>
          </View>
          <Badge status={deal.status} />
        </View>
        <View className="flex-row flex-wrap items-center justify-between pt-3 border-t border-slate-100 gap-3">
          <View>
            <Muted>Total</Muted>
            <Text className="text-lg font-bold text-slate-900">
              {formatMoney(deal.total_price, deal.currency)}
            </Text>
          </View>
          <View>
            <Muted>Locked version</Muted>
            <Text className="text-sm font-semibold text-slate-800">
              {lockedVersionText}
            </Text>
          </View>
          <View>
            <Muted>Your role</Muted>
            <Text className="text-sm font-semibold text-indigo-600 capitalize">
              {user.isAdmin || user.roleLabel === "Admin" ? "admin" : role}
            </Text>
          </View>
        </View>
      </Card>

      {/* Money card */}
      {balances && (
        <Card className="mb-4">
          <H2 className="mb-3">Money</H2>
          <View className="flex-row flex-wrap justify-between gap-4">
            {balances.client_wallet !== null && (
              <View className="flex-1 min-w-[120px]">
                <Muted>{role === "client" ? "Your wallet" : "Client wallet"}</Muted>
                <Text className="text-base font-bold text-slate-900 mt-1">
                  {formatMoney(balances.client_wallet, balances.currency)}
                </Text>
              </View>
            )}
            <View className="flex-1 min-w-[120px]">
              <Muted>Escrow</Muted>
              <Text className="text-base font-bold text-slate-900 mt-1">
                {formatMoney(totalEscrow, balances.currency)}
              </Text>
            </View>
            {balances.freelancer_wallet !== null && (
              <View className="flex-1 min-w-[120px]">
                <Muted>
                  {role === "freelancer" ? "Your wallet" : "Freelancer wallet"}
                </Muted>
                <Text className="text-base font-bold text-slate-900 mt-1">
                  {formatMoney(balances.freelancer_wallet, balances.currency)}
                </Text>
              </View>
            )}
          </View>

          {role === "client" && isLocked && (
            <View className="mt-4 pt-4 border-t border-slate-100">
              <Text className="text-xs font-semibold text-slate-700 mb-1">
                {deal.currency === "INR"
                  ? "Amount (₹)"
                  : "Amount (¥, whole yen)"}
              </Text>
              <View className="flex-row flex-wrap items-center gap-2">
                <TextInput
                  value={topUpAmount}
                  onChangeText={setTopUpAmount}
                  placeholder={
                    deal.currency === "INR" ? "e.g. 5000.00" : "e.g. 50000"
                  }
                  keyboardType="numeric"
                  className="bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900 flex-1 min-w-[140px]"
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

          {topUpError && <ErrorBox message={topUpError} className="mt-3" />}

          {hasFundByTransfer && (
            <View className="mt-3 bg-indigo-50 border border-indigo-200 rounded-lg p-2.5">
              <Text className="text-xs font-medium text-indigo-800">
                Escrow moved from the original deal (simulated transfer).
              </Text>
            </View>
          )}

          <Text className="text-xs text-slate-500 mt-3">
            Simulated ledger: no real money moves (golden rule 2).
          </Text>
        </Card>
      )}

      {/* Contract card */}
      <Card className="mb-4">
        <View className="flex-row items-center justify-between gap-3 mb-3">
          <View>
            <H2>Contract version {deal.latest_version.number}</H2>
            <Muted className="font-mono mt-0.5">
              Hash: {deal.latest_version.content_hash.slice(0, 12)}
            </Muted>
          </View>
          {isLocked && <Badge status="pass" label="Locked" />}
        </View>

        <View className="flex-row flex-wrap items-center gap-6 py-2 border-t border-b border-slate-100 my-2">
          <View>
            <Muted>Client accepted</Muted>
            <Text className="text-sm font-semibold text-slate-800 mt-0.5">
              {deal.latest_version.client_accepted_at
                ? formatDate(deal.latest_version.client_accepted_at)
                : "—"}
            </Text>
          </View>
          <View>
            <Muted>Freelancer accepted</Muted>
            <Text className="text-sm font-semibold text-slate-800 mt-0.5">
              {deal.latest_version.freelancer_accepted_at
                ? formatDate(deal.latest_version.freelancer_accepted_at)
                : "—"}
            </Text>
          </View>
        </View>

        {contractError && <ErrorBox message={contractError} className="mb-3" />}

        {canAcceptContract && (
          <View className="mt-2">
            <Button
              variant="primary"
              onPress={handleAcceptContract}
              loading={acceptingContract}
              disabled={acceptingContract}
              title={`Accept contract v${deal.latest_version.number}`}
            />
          </View>
        )}

        <Text className="text-xs text-slate-500 mt-2">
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
        <Card className="mb-4">
          <H2 className="mb-1">Handover from the previous freelancer</H2>
          <Text className="text-xs text-slate-500 mb-3">
            Only work from paid milestones is shared (contract clause 7).
          </Text>

          {handoverError && (
            <ErrorBox message={handoverError} className="mb-3" />
          )}

          {handover && (
            <View className="gap-3">
              {/* Summary */}
              {handover.summary && handover.summary.length > 0 && (
                <View className="bg-slate-50 border border-slate-200 rounded-lg p-3 gap-1">
                  <Text className="text-xs font-bold text-slate-800 mb-0.5">
                    Summary
                  </Text>
                  {handover.summary.map((item, idx) => {
                    const text = extractHandoverText(item, "text");
                    return text ? (
                      <Text
                        key={idx}
                        className="text-xs text-slate-700 leading-relaxed"
                      >
                        • {text}
                      </Text>
                    ) : null;
                  })}
                </View>
              )}

              {/* Agreed */}
              {handover.agreed && handover.agreed.length > 0 && (
                <View className="gap-1.5">
                  <Text className="text-xs font-bold text-slate-800">
                    Agreed milestones
                  </Text>
                  {handover.agreed.map((item, idx) => {
                    const { position, title, doneWhen } =
                      extractAgreedItem(item);
                    return (
                      <View
                        key={idx}
                        className="bg-slate-50 border border-slate-200 rounded-lg p-2.5 gap-1"
                      >
                        <Text className="text-xs font-bold text-slate-900">
                          {position ? `Milestone ${position}: ` : ""}
                          {title}
                        </Text>
                        {doneWhen.map((dw, dIdx) => (
                          <Text
                            key={dIdx}
                            className="text-xs text-slate-600 pl-1"
                          >
                            • {dw}
                          </Text>
                        ))}
                      </View>
                    );
                  })}
                </View>
              )}

              {/* Files shared */}
              {handover.files_shared && handover.files_shared.length > 0 && (
                <View className="gap-1.5">
                  <Text className="text-xs font-bold text-slate-800">
                    Shared files
                  </Text>
                  <View className="gap-1">
                    {handover.files_shared.map((item, idx) => {
                      const fname = extractHandoverText(item, "filename");
                      return (
                        <View
                          key={idx}
                          className="flex-row items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5"
                        >
                          <Text className="text-xs text-slate-500">📄</Text>
                          <Text className="text-xs font-medium text-slate-800">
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
                <View className="gap-1.5">
                  <Text className="text-xs font-bold text-slate-800">
                    Shared links
                  </Text>
                  <View className="gap-1">
                    {handover.links_shared.map((item, idx) => {
                      const link = extractHandoverText(item, "text");
                      return (
                        <View
                          key={idx}
                          className="flex-row items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5"
                        >
                          <Text className="text-xs text-slate-500">🔗</Text>
                          <Text className="text-xs font-medium text-indigo-600">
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
          className={`mb-4 ${
            !rescue && overdueMilestone ? "bg-rose-50 border-rose-200" : ""
          }`}
        >
          {rescue ? (
            <View>
              <View className="flex-row items-center justify-between gap-3 mb-3">
                <View>
                  <H2>Rescue</H2>
                  <Muted>Replacement freelancer search</Muted>
                </View>
                <Badge status={rescue.status} />
              </View>
              {rescueError && (
                <ErrorBox message={rescueError} className="mb-3" />
              )}
              <Button
                variant="primary"
                onPress={() => router.push(`/rescue/${deal.id}`)}
                title="Open rescue"
              />
            </View>
          ) : overdueMilestone ? (
            <View>
              <View className="mb-3">
                <Text className="text-sm font-semibold text-rose-900">
                  Milestone {overdueMilestone.position} is overdue with no word
                  from the freelancer.
                </Text>
              </View>
              {rescueError && (
                <ErrorBox message={rescueError} className="mb-3" />
              )}
              <Button
                variant="danger"
                onPress={() => router.push(`/rescue/${deal.id}`)}
                title="Freelancer not responding? Start a rescue"
              />
            </View>
          ) : (
            <View>
              <H2 className="mb-2">Rescue</H2>
              {rescueError && <ErrorBox message={rescueError} />}
            </View>
          )}
        </Card>
      )}

      {/* Milestones */}
      <View className="mb-4">
        <H2 className="mb-3">Milestones</H2>
        {deal.milestones.length === 0 ? (
          <Card>
            <Muted>No milestones yet.</Muted>
          </Card>
        ) : (
          <View className="gap-3">
            {deal.milestones.map((m) => {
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
                <Card key={m.id}>
                  <View className="flex-row items-start justify-between gap-2 mb-2">
                    <View className="flex-1">
                      <Text className="text-xs font-semibold uppercase tracking-wider text-indigo-600 mb-0.5">
                        Milestone {m.position}
                      </Text>
                      <Text className="text-base font-bold text-slate-900">
                        {m.title}
                      </Text>
                    </View>
                    <Badge status={m.status} />
                  </View>
                  <View className="flex-row items-center gap-4 mb-3">
                    <Text className="text-sm font-semibold text-slate-800">
                      {formatMoney(m.price, deal.currency)}
                    </Text>
                    {m.due_date ? (
                      <Muted>Due {formatDate(m.due_date)}</Muted>
                    ) : null}
                  </View>
                  {doneWhen.length > 0 && (
                    <View className="bg-slate-50 rounded-lg p-3 mb-3 border border-slate-100">
                      <Text className="text-xs font-semibold text-slate-700 mb-1.5">
                        Done when:
                      </Text>
                      {doneWhen.map((bullet, idx) => (
                        <View
                          key={idx}
                          className="flex-row items-start gap-2 mb-1"
                        >
                          <Text className="text-slate-400 leading-tight">•</Text>
                          <Text className="text-sm text-slate-600 flex-1 leading-tight">
                            {bullet}
                          </Text>
                        </View>
                      ))}
                    </View>
                  )}

                  {/* AI Submission Check report: shown when submitted, revision, or paid */}
                  {showReport && (
                    <View className="pt-3 border-t border-slate-100 mb-3">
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
                    <View className="pt-3 border-t border-slate-100 mb-3">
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
                    <View className="pt-3 border-t border-slate-100 mb-3">
                      <DisputePanel
                        dealId={deal.id}
                        milestoneId={m.id}
                        onReloadDeal={() => loadDealData(true)}
                      />
                    </View>
                  )}

                  {/* Milestone actions */}
                  <View className="pt-2 border-t border-slate-100">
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
                      <View className="gap-2">
                        <Muted className="text-xs">
                          No work and no reply. Your money is still in escrow.
                          You can give more time, take the money back, or move
                          the work with AI Rescue. More time restarts the grace
                          period.
                        </Muted>
                        {confirmCancelMilestoneId !== m.id ? (
                          <View className="flex-row flex-wrap items-center gap-2">
                            <Button
                              variant="primary"
                              onPress={() => {
                                void handleGhostedChoice(m.id, "extend");
                              }}
                              loading={actingMilestoneId === m.id}
                              disabled={
                                actingMilestoneId !== null ||
                                disputingMilestoneId !== null
                              }
                              title="Give more time"
                              className="py-1.5 px-3"
                            />
                            <Button
                              variant="secondary"
                              onPress={() => setConfirmCancelMilestoneId(m.id)}
                              disabled={
                                actingMilestoneId !== null ||
                                disputingMilestoneId !== null
                              }
                              title="Cancel and get money back"
                              className="py-1.5 px-3"
                            />
                          </View>
                        ) : (
                          <View className="bg-rose-50 border border-rose-200 rounded-xl p-3 gap-2.5">
                            <Text className="text-xs font-medium text-rose-900">
                              This ends the milestone and returns the money to
                              your wallet. You cannot undo it.
                            </Text>
                            <View className="flex-row flex-wrap items-center gap-2">
                              <Button
                                variant="secondary"
                                onPress={() => setConfirmCancelMilestoneId(null)}
                                disabled={actingMilestoneId !== null}
                                title="Keep milestone"
                                className="py-1.5 px-3"
                              />
                              <Button
                                variant="danger"
                                onPress={() => {
                                  void handleGhostedChoice(m.id, "cancel_refund");
                                }}
                                loading={actingMilestoneId === m.id}
                                disabled={actingMilestoneId !== null}
                                title="Yes, cancel milestone"
                                className="py-1.5 px-3"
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
                              variant="danger"
                              onPress={() => setConfirmDisputeMilestoneId(m.id)}
                              disabled={
                                disputingMilestoneId !== null ||
                                actingMilestoneId !== null
                              }
                              title="Open a dispute"
                              className="py-1.5 px-3"
                            />
                          </View>
                        ) : (
                          <View className="bg-rose-50 border border-rose-200 rounded-xl p-3 gap-2.5">
                            <Text className="text-xs font-medium text-rose-900">
                              A neutral admin will decide. Money stays in escrow
                              until then.
                            </Text>
                            <View className="flex-row flex-wrap items-center gap-2">
                              <Button
                                variant="secondary"
                                onPress={() =>
                                  setConfirmDisputeMilestoneId(null)
                                }
                                disabled={disputingMilestoneId !== null}
                                title="Cancel"
                                className="py-1.5 px-3"
                              />
                              <Button
                                variant="danger"
                                onPress={() => {
                                  void handleOpenDispute(m.id);
                                }}
                                loading={disputingMilestoneId === m.id}
                                disabled={
                                  disputingMilestoneId !== null ||
                                  actingMilestoneId !== null
                                }
                                title="Confirm"
                                className="py-1.5 px-3"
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
              );
            })}
          </View>
        )}
      </View>

      {/* Deal tools */}
      <View className="mb-4 gap-4">
        <H2>Deal tools</H2>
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
        <H2 className="mb-3">Trust</H2>
        <View className="flex-row items-center justify-between flex-wrap gap-3">
          <View className="flex-row items-center gap-2">
            {isVerified ? (
              <View className="flex-row items-center gap-1.5 bg-emerald-50 border border-emerald-200 px-3 py-1.5 rounded-full">
                <Text className="text-emerald-700 font-bold">✓</Text>
                <Text className="text-sm font-semibold text-emerald-800">
                  Event log verified
                </Text>
              </View>
            ) : (
              <View className="flex-row items-center gap-1.5 bg-rose-50 border border-rose-200 px-3 py-1.5 rounded-full">
                <Text className="text-rose-700 font-bold">⚠️</Text>
                <Text className="text-sm font-semibold text-rose-800">
                  Event log verification warning
                </Text>
              </View>
            )}
          </View>
          <Muted>
            {eventCount} {eventCount === 1 ? "event" : "events"} in audit chain
          </Muted>
        </View>

        {/* M9-03: Event log toggle */}
        <View className="mt-4 pt-4 border-t border-slate-100">
          <View className="flex-row items-center justify-between mb-2">
            <Button
              variant="secondary"
              onPress={() => setShowEventLog((prev) => !prev)}
              title={showEventLog ? "Hide event log" : "Show event log"}
              className="py-1 px-3"
            />
          </View>

          {showEventLog && (
            <View className="gap-2.5 mt-2">
              <Text className="text-sm font-bold text-slate-800">
                Event log (hash-chained: each event includes the hash of the one
                before)
              </Text>
              {sortedEvents.length === 0 ? (
                <Muted className="text-xs">No events yet.</Muted>
              ) : (
                <View className="gap-2">
                  {sortedEvents.map((evt) => (
                    <View
                      key={evt.seq}
                      className="bg-slate-50 border border-slate-200 rounded-lg p-3"
                    >
                      <View className="flex-row items-center justify-between flex-wrap gap-2 mb-1">
                        <View className="flex-row items-center gap-2">
                          <View className="bg-slate-200 px-2 py-0.5 rounded-full">
                            <Text className="text-xs font-mono font-bold text-slate-700">
                              #{evt.seq}
                            </Text>
                          </View>
                          <Text className="text-xs font-bold text-slate-900">
                            {evt.event_type}
                          </Text>
                        </View>
                        <Text className="text-xs text-slate-500">
                          {formatDate(evt.created_at)}
                        </Text>
                      </View>
                      <View className="flex-row flex-wrap items-center gap-4 mt-1">
                        <Text className="text-xs font-mono text-slate-600">
                          hash:{" "}
                          <Text className="font-semibold text-slate-800">
                            {evt.hash.slice(0, 10)}
                          </Text>
                        </Text>
                        <Text className="text-xs font-mono text-slate-600">
                          prev:{" "}
                          <Text className="font-semibold text-slate-800">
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
