import React, { useCallback, useRef, useState } from "react";
import { View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { Text } from "@/components/reusables/text";
import {
  Badge,
  Button,
  Card,
  ErrorBox,
  H1,
  Loading,
  Muted,
  Progress,
  Screen,
  SectionTitle,
  StatTile,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { useSession } from "@/lib/session";
import {
  CurrencySummary,
  DEAL_STATUSES,
  MILESTONE_STATUSES,
  summarize,
} from "@/lib/summary";
import {
  DealDetailOut,
  DealStatus,
  MilestoneStatus,
  ProfileOut,
} from "@/lib/types";
import { cn } from "@/lib/utils";

const DEAL_STATUS_LABEL: Record<DealStatus, string> = {
  draft: "Draft",
  locked: "Locked",
  completed: "Completed",
  cancelled: "Cancelled",
};

const DEAL_STATUS_BAR: Record<DealStatus, string> = {
  draft: "bg-muted-foreground",
  locked: "bg-primary",
  completed: "bg-success",
  cancelled: "bg-muted-foreground",
};

const MILESTONE_STATUS_LABEL: Record<MilestoneStatus, string> = {
  draft: "Draft",
  funded: "Funded",
  submitted: "Submitted",
  revision: "Revision",
  paid: "Paid",
  disputed: "Disputed",
  ghosted: "Ghosted",
  refunded: "Refunded",
  transferred: "Transferred",
};

const MILESTONE_STATUS_BAR: Record<MilestoneStatus, string> = {
  draft: "bg-muted-foreground",
  funded: "bg-primary",
  submitted: "bg-warning",
  revision: "bg-warning",
  paid: "bg-success",
  disputed: "bg-destructive",
  ghosted: "bg-destructive",
  refunded: "bg-muted-foreground",
  transferred: "bg-muted-foreground",
};

function BarRow({
  label,
  count,
  maxCount,
  barClass,
}: {
  label: string;
  count: number;
  maxCount: number;
  barClass: string;
}) {
  const percent =
    maxCount > 0 && count > 0
      ? Math.min(100, Math.round((count / maxCount) * 100))
      : 0;

  return (
    <View className="gap-1">
      <View className="flex-row items-center justify-between gap-2">
        <Text className="text-xs font-medium text-foreground flex-1 min-w-0">
          {label}
        </Text>
        <Text
          className="text-xs font-semibold text-foreground shrink-0"
          style={{ fontVariant: ["tabular-nums"] }}
        >
          {count}
        </Text>
      </View>
      <Progress
        value={percent}
        className="bg-muted"
        indicatorClassName={barClass}
      />
    </View>
  );
}

function CurrencySection({ summary }: { summary: CurrencySummary }) {
  const maxDealCount = Math.max(
    ...DEAL_STATUSES.map((s) => summary.dealsByStatus[s]),
    0
  );
  const milestoneEntries = MILESTONE_STATUSES.map((status) => ({
    status,
    count: summary.milestonesByStatus[status] ?? 0,
  })).filter((item) => item.count > 0);
  const maxMilestoneCount =
    milestoneEntries.length > 0
      ? Math.max(...milestoneEntries.map((item) => item.count))
      : 0;

  return (
    <View className="gap-4">
      <SectionTitle title={summary.currency} icon="wallet" />

      <View className="flex-row flex-wrap -mx-1.5">
        <View className="w-1/2 sm:w-1/4 p-1.5">
          <StatTile
            label="Contract value"
            value={formatMoney(summary.totalContractValue, summary.currency)}
            icon="work"
            tone="slate"
            className="grow"
          />
        </View>
        <View className="w-1/2 sm:w-1/4 p-1.5">
          <StatTile
            label="Paid"
            value={formatMoney(summary.paidValue, summary.currency)}
            icon="check"
            tone="emerald"
            className="grow"
          />
        </View>
        <View className="w-1/2 sm:w-1/4 p-1.5">
          <StatTile
            label="In escrow"
            value={formatMoney(summary.escrowValue, summary.currency)}
            icon="lock"
            tone="indigo"
            className="grow"
          />
        </View>
        <View className="w-1/2 sm:w-1/4 p-1.5">
          <StatTile
            label="Refunded"
            value={formatMoney(summary.refundedValue, summary.currency)}
            icon="history"
            tone="amber"
            className="grow"
          />
        </View>
      </View>

      <Card className="gap-4">
        <SectionTitle title="Deals" icon="work" />

        <View className="flex-row flex-wrap gap-4 pb-3 border-b border-border">
          <View className="min-w-[80px] flex-1">
            <Muted className="text-xs">Total</Muted>
            <Text className="text-base font-bold text-foreground mt-0.5">
              {summary.dealCount}
            </Text>
          </View>
          <View className="min-w-[80px] flex-1">
            <Muted className="text-xs">As client</Muted>
            <Text className="text-base font-bold text-foreground mt-0.5">
              {summary.asClient}
            </Text>
          </View>
          <View className="min-w-[80px] flex-1">
            <Muted className="text-xs">As freelancer</Muted>
            <Text className="text-base font-bold text-foreground mt-0.5">
              {summary.asFreelancer}
            </Text>
          </View>
        </View>

        <View className="gap-3">
          {DEAL_STATUSES.map((status) => (
            <BarRow
              key={status}
              label={DEAL_STATUS_LABEL[status]}
              count={summary.dealsByStatus[status]}
              maxCount={maxDealCount}
              barClass={DEAL_STATUS_BAR[status]}
            />
          ))}
        </View>
      </Card>

      <Card className="gap-4">
        <SectionTitle title="Milestones by status" icon="summary" />

        <View className="flex-row flex-wrap gap-4 pb-3 border-b border-border">
          <View className="min-w-[110px] flex-1">
            <Muted className="text-xs">Open disputes</Muted>
            <Text
              className={cn(
                "text-base font-bold mt-0.5",
                summary.openDisputes > 0
                  ? "text-destructive"
                  : "text-foreground"
              )}
            >
              {summary.openDisputes}
            </Text>
          </View>
          <View className="min-w-[110px] flex-1">
            <Muted className="text-xs">Ghosted milestones</Muted>
            <Text
              className={cn(
                "text-base font-bold mt-0.5",
                summary.ghostedMilestones > 0
                  ? "text-destructive"
                  : "text-foreground"
              )}
            >
              {summary.ghostedMilestones}
            </Text>
          </View>
        </View>

        {milestoneEntries.length === 0 ? (
          <Muted>No milestones yet.</Muted>
        ) : (
          <View className="gap-3">
            {milestoneEntries.map(({ status, count }) => (
              <BarRow
                key={status}
                label={MILESTONE_STATUS_LABEL[status]}
                count={count}
                maxCount={maxMilestoneCount}
                barClass={MILESTONE_STATUS_BAR[status]}
              />
            ))}
          </View>
        )}
      </Card>
    </View>
  );
}

export default function SummaryScreen() {
  const router = useRouter();
  const { user } = useSession();
  const userId = user?.id ?? null;
  const requestSeqRef = useRef<number>(0);

  const [deals, setDeals] = useState<DealDetailOut[] | null>(null);
  const [profile, setProfile] = useState<ProfileOut | null>(null);
  const [profileError, setProfileError] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [needsVerify, setNeedsVerify] = useState<boolean>(false);

  const fetchSummary = useCallback(
    async (isRefresh = false) => {
      if (!userId) return;
      const seq = ++requestSeqRef.current;

      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);
      setNeedsVerify(false);
      setProfileError(false);

      try {
        const profilePromise = api<ProfileOut>("/me/profile")
          .then((data) => ({ data, failed: false as const }))
          .catch((err: unknown) => {
            if (err instanceof ApiError && err.status === 404) {
              return { data: null, failed: false as const };
            }
            return { data: null, failed: true as const };
          });

        const [dealsData, profileResult] = await Promise.all([
          api<DealDetailOut[]>("/deals"),
          profilePromise,
        ]);

        if (seq !== requestSeqRef.current) return;
        setDeals(dealsData);
        setProfile(profileResult.data);
        setProfileError(profileResult.failed);
      } catch (err: unknown) {
        if (seq !== requestSeqRef.current) return;
        if (err instanceof ApiError) {
          setError(err.message);
          setNeedsVerify(
            err.status === 403 &&
              err.message.toLowerCase().includes("verify your email")
          );
        } else if (err instanceof Error) {
          setError(err.message);
        } else {
          setError("Failed to load summary.");
        }
      } finally {
        if (seq === requestSeqRef.current) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [userId]
  );

  useFocusEffect(
    useCallback(() => {
      void fetchSummary(false);
    }, [fetchSummary])
  );

  if (!user) {
    return null;
  }

  const summaries = deals ? summarize(deals, user.id) : [];

  return (
    <Screen>
      <View className="flex-row items-center justify-between mb-6 flex-wrap gap-3">
        <H1>My summary</H1>
        <View className="flex-row flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            onPress={() => {
              void fetchSummary(true);
            }}
            loading={refreshing}
            disabled={refreshing}
            title="Refresh"
          />
          <Button
            variant="secondary"
            onPress={() => router.push("/")}
            title="Deals"
          />
        </View>
      </View>

      {error ? (
        <ErrorBox message={error} className="mb-4">
          {needsVerify ? (
            <View className="flex-row">
              <Button
                variant="secondary"
                onPress={() => router.push("/inbox")}
                title="Open demo inbox"
              />
            </View>
          ) : null}
        </ErrorBox>
      ) : null}

      {loading && !deals ? (
        <Loading message="Loading summary..." />
      ) : (
        <View className="gap-6">
          {summaries.length === 0 ? (
            <Card className="items-center py-10 gap-2">
              <Text className="text-base text-muted-foreground font-medium">
                No deals yet.
              </Text>
              <Muted>
                Your contract values and milestone counts will appear here once
                you have deals.
              </Muted>
            </Card>
          ) : (
            summaries.map((item) => (
              <CurrencySection key={item.currency} summary={item} />
            ))
          )}

          {profile !== null ? (
            <Card className="gap-3">
              <SectionTitle
                title="Trust"
                icon="verified"
                right={
                  profile.trust.status === "new" ||
                  profile.trust.completed_milestones < 2 ? (
                    <Badge status="new" label="New freelancer" />
                  ) : undefined
                }
              />

              {(profile.trust.status === "new" ||
                profile.trust.completed_milestones < 2) && (
                <Text className="text-sm text-muted-foreground">
                  Fewer than two completed milestones, so no score yet.
                </Text>
              )}

              <View className="flex-row flex-wrap gap-4 pt-2 border-t border-border">
                <View className="min-w-[120px] flex-1">
                  <Muted>Completed milestones</Muted>
                  <Text className="text-base font-bold text-foreground mt-0.5">
                    {profile.trust.completed_milestones}
                  </Text>
                </View>
                <View className="min-w-[120px] flex-1">
                  <Muted>On time</Muted>
                  <Text className="text-base font-bold text-foreground mt-0.5">
                    {profile.trust.on_time_percent !== null
                      ? `${profile.trust.on_time_percent}%`
                      : "—"}
                  </Text>
                </View>
                <View className="min-w-[120px] flex-1">
                  <Muted>Deals abandoned</Muted>
                  <Text className="text-base font-bold text-foreground mt-0.5">
                    {profile.trust.deals_abandoned}
                  </Text>
                </View>
              </View>
            </Card>
          ) : profileError ? (
            <Muted>Trust facts could not be loaded.</Muted>
          ) : null}

          {user.isAdmin && (
            <View className="flex-row">
              <Button
                variant="secondary"
                onPress={() => router.push("/admin-usage")}
                title="AI usage (admin)"
              />
            </View>
          )}

          <Muted className="text-center mt-2">
            Money is simulated. Amounts come from your own deals only.
          </Muted>
        </View>
      )}
    </Screen>
  );
}
