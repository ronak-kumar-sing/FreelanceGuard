import React, { useCallback, useState } from "react";
import { Pressable, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { Text } from "@/components/reusables/text";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBox,
  H1,
  IconButton,
  ListGroup,
  ListRow,
  Muted,
  Screen,
  SectionTitle,
  Skeleton,
} from "@/components/ui";
import { Icon } from "@/components/icon";
import { MoneyPanel, type MoneySegment } from "@/components/money-panel";
import { MilestoneTrack } from "@/components/milestone-track";
import { useSession } from "@/lib/session";
import { api, ApiError } from "@/lib/api";
import { Currency, DealDetailOut } from "@/lib/types";
import { formatMoney } from "@/lib/format";
import { pendingActions } from "@/lib/activity";
import { summarize } from "@/lib/summary";
import { colors } from "@/lib/theme";

function notFundedValue(deals: DealDetailOut[], currency: Currency): number {
  let total = 0;
  for (const deal of deals) {
    if (deal.currency !== currency || deal.status === "cancelled") continue;
    for (const milestone of deal.milestones) {
      if (milestone.status === "draft") {
        total += milestone.price;
      }
    }
  }
  return Math.max(0, total);
}

export default function DealsListScreen() {
  const { user } = useSession();
  const router = useRouter();

  const [deals, setDeals] = useState<DealDetailOut[] | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [needsVerify, setNeedsVerify] = useState<boolean>(false);

  const isAsha =
    user !== null &&
    (user.name === "Asha" ||
      user.name === "Asha Client" ||
      user.id === "00000000-0000-0000-0000-000000000001");

  const fetchDeals = useCallback(
    async (isRefresh = false) => {
      if (!user) return;
      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);
      setNeedsVerify(false);

      try {
        const data = await api<DealDetailOut[]>("/deals");
        setDeals(data);
      } catch (err: unknown) {
        if (err instanceof ApiError) {
          setError(err.message);
          setNeedsVerify(
            err.status === 403 &&
              err.message.toLowerCase().includes("verify your email")
          );
        } else if (err instanceof Error) {
          setError(err.message);
        } else {
          setError("An unexpected error occurred.");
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
      fetchDeals();
    }, [fetchDeals])
  );

  if (!user) {
    return null;
  }

  const pendingCount = deals
    ? deals.reduce(
        (sum, deal) => sum + pendingActions(deal, user.id).length,
        0
      )
    : 0;

  const showMoneyPanels = !loading && !error && deals !== null && deals.length > 0;
  const summaries = showMoneyPanels ? summarize(deals, user.id) : [];

  return (
    <Screen>
      <View className="flex-row items-start justify-between gap-3 mb-6">
        <View className="flex-1 min-w-0">
          <H1>Deals</H1>
          <Muted className="mt-0.5">
            Contracts, milestones and escrow in one place.
          </Muted>
        </View>
        <IconButton
          icon="refresh"
          label="Refresh"
          onPress={() => fetchDeals(true)}
          loading={refreshing}
          className="shrink-0"
        />
      </View>

      {showMoneyPanels && summaries.length > 0 && (
        <View className="gap-3 mb-6">
          {summaries.map((summary) => {
            const notFunded = notFundedValue(deals, summary.currency);
            const segments: MoneySegment[] = [
              {
                key: "paid",
                label: "Paid",
                value: summary.paidValue,
                text: formatMoney(summary.paidValue, summary.currency),
                tone: "paid",
              },
              {
                key: "escrow",
                label: "In escrow",
                value: summary.escrowValue,
                text: formatMoney(summary.escrowValue, summary.currency),
                tone: "escrow",
              },
              {
                key: "open",
                label: "Not funded yet",
                value: notFunded,
                text: formatMoney(notFunded, summary.currency),
                tone: "open",
              },
            ];
            const label =
              summaries.length > 1
                ? `Held in escrow, ${summary.currency}`
                : "Held in escrow";

            return (
              <MoneyPanel
                key={summary.currency}
                label={label}
                amount={formatMoney(summary.escrowValue, summary.currency)}
                segments={segments}
                note="Simulated money"
              />
            );
          })}
        </View>
      )}

      {pendingCount > 0 && (
        <ListGroup className="mb-6">
          <ListRow
            title={
              pendingCount === 1
                ? "1 thing needs you"
                : `${pendingCount} things need you`
            }
            subtitle="Open Activity"
            left={<Icon name="activity" size={20} color={colors.warning} />}
            onPress={() => router.push("/activity")}
          />
        </ListGroup>
      )}

      {error && (
        <ErrorBox message={error} className="mb-6">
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
      )}

      <SectionTitle
        title="Your deals"
        className="mb-3"
        right={
          isAsha ? (
            <Button
              variant="primary"
              size="sm"
              icon="add"
              onPress={() => router.push("/deals/new")}
              title="New deal"
            />
          ) : deals ? (
            <Text
              className="text-xs font-semibold text-muted-foreground"
              style={{ fontVariant: ["tabular-nums"] }}
            >
              {deals.length}
            </Text>
          ) : undefined
        }
      />

      {loading && !deals ? (
        <View className="gap-3">
          <Skeleton className="h-24 w-full rounded-2xl" />
          <Skeleton className="h-24 w-full rounded-2xl" />
          <Skeleton className="h-24 w-full rounded-2xl" />
        </View>
      ) : deals && deals.length === 0 ? (
        <Card>
          <EmptyState icon="work" title="No deals yet">
            <View className="flex-row flex-wrap items-center justify-center gap-2 mt-1">
              <Button
                variant="secondary"
                onPress={() => router.push("/invites")}
                title="My invites"
              />
              <Button
                variant="secondary"
                onPress={() => fetchDeals(true)}
                loading={refreshing}
                title="Refresh"
              />
              {isAsha && (
                <Button
                  variant="primary"
                  onPress={() => router.push("/deals/new")}
                  title="New deal"
                />
              )}
            </View>
          </EmptyState>
        </Card>
      ) : (
        <ListGroup>
          {deals?.map((deal) => {
            const milestoneCount = deal.milestones.length;
            const paidCount = deal.milestones.filter(
              (m) => m.status === "paid"
            ).length;

            const roleText =
              deal.client_id === user.id
                ? "You are the client"
                : deal.freelancer_id === user.id
                ? "You are the freelancer"
                : "Viewer";

            return (
              <Pressable
                key={deal.id}
                onPress={() => router.push(`/deals/${deal.id}`)}
                accessibilityRole="button"
                accessibilityLabel={deal.title}
                className="min-h-14 px-4 py-3.5 active:bg-muted"
              >
                <View className="flex-row items-center gap-3">
                  <View className="flex-1 min-w-0 gap-2">
                    <View className="flex-row items-start justify-between gap-2">
                      <Text
                        numberOfLines={2}
                        className="text-sm font-semibold text-foreground flex-1 min-w-0"
                      >
                        {deal.title}
                      </Text>
                      <Badge status={deal.status} className="shrink-0" />
                    </View>

                    <View className="flex-row items-baseline justify-between gap-2 flex-wrap">
                      <Text
                        className="text-sm font-bold text-foreground"
                        style={{ fontVariant: ["tabular-nums"] }}
                      >
                        {formatMoney(deal.total_price, deal.currency)}
                      </Text>
                      <Text
                        className="text-xs text-muted-foreground"
                        style={{ fontVariant: ["tabular-nums"] }}
                      >
                        {paidCount} of {milestoneCount} paid
                      </Text>
                    </View>

                    <MilestoneTrack
                      statuses={deal.milestones.map((m) => m.status)}
                    />

                    <Text className="text-xs text-muted-foreground">
                      {roleText} · {deal.country} · {deal.currency}
                    </Text>
                  </View>
                  <View className="shrink-0">
                    <Icon
                      name="chevron"
                      size={16}
                      color={colors.mutedForeground}
                    />
                  </View>
                </View>
              </Pressable>
            );
          })}
        </ListGroup>
      )}
    </Screen>
  );
}
