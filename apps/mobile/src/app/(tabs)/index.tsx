import React, { useCallback, useState } from "react";
import { View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { Text } from "@/components/reusables/text";
import {
  ActionTile,
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBox,
  H1,
  IconButton,
  Muted,
  Screen,
  SectionTitle,
  Separator,
  Skeleton,
} from "@/components/ui";
import { Icon } from "@/components/icon";
import { useSession } from "@/lib/session";
import { api, ApiError } from "@/lib/api";
import { DealDetailOut } from "@/lib/types";
import { formatMoney } from "@/lib/format";
import { pendingActions } from "@/lib/activity";
import { colors } from "@/lib/theme";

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

  return (
    <Screen>
      <View className="gap-3 mb-5">
        <View className="flex-row items-start justify-between gap-3">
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
        {isAsha && (
          <Button
            variant="primary"
            icon="add"
            onPress={() => router.push("/deals/new")}
            title="New deal"
            className="w-full"
          />
        )}
      </View>

      <View className="flex-row flex-wrap -mx-1.5 mb-5">
        <View className="w-1/2 sm:w-1/4 p-1.5">
          <ActionTile
            icon="activity"
            title="Activity"
            subtitle="Needs you and recent"
            count={pendingCount}
            onPress={() => router.push("/activity")}
            className="grow"
          />
        </View>
        <View className="w-1/2 sm:w-1/4 p-1.5">
          <ActionTile
            icon="summary"
            title="My summary"
            subtitle="Money and milestones"
            onPress={() => router.push("/summary")}
            className="grow"
          />
        </View>
        <View className="w-1/2 sm:w-1/4 p-1.5">
          <ActionTile
            icon="profile"
            title="Profile"
            subtitle="Skills and trust"
            onPress={() => router.push("/profile")}
            className="grow"
          />
        </View>
        <View className="w-1/2 sm:w-1/4 p-1.5">
          <ActionTile
            icon="invites"
            title="My invites"
            subtitle="Rescue work offers"
            onPress={() => router.push("/invites")}
            className="grow"
          />
        </View>
      </View>

      {error && (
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
      )}

      <SectionTitle
        title="Your deals"
        className="mb-3"
        right={
          deals ? (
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
        <View className="gap-3">
          {deals?.map((deal) => {
            const milestoneCount = deal.milestones.length;
            const milestoneText = `${milestoneCount} ${
              milestoneCount === 1 ? "milestone" : "milestones"
            }`;

            const roleText =
              deal.client_id === user.id
                ? "You are the client"
                : deal.freelancer_id === user.id
                ? "You are the freelancer"
                : "Viewer";

            return (
              <Card
                key={deal.id}
                onPress={() => router.push(`/deals/${deal.id}`)}
              >
                <View className="flex-row items-start justify-between gap-3 mb-2">
                  <View className="flex-row items-start gap-3 flex-1 min-w-0">
                    <View className="w-10 h-10 rounded-xl bg-accent items-center justify-center shrink-0">
                      <Icon name="work" size={20} color={colors.primary} />
                    </View>
                    <View className="flex-1 min-w-0">
                      <Text
                        numberOfLines={2}
                        className="text-base font-bold text-foreground mb-1"
                      >
                        {deal.title}
                      </Text>
                      <Muted>
                        {deal.country} · {deal.currency} · {milestoneText}
                      </Muted>
                    </View>
                  </View>
                  <Badge status={deal.status} className="shrink-0" />
                </View>
                <Separator className="mt-1 mb-3" />
                <View className="flex-row items-center justify-between gap-2">
                  <Text
                    className="text-sm font-bold text-foreground shrink-0"
                    style={{ fontVariant: ["tabular-nums"] }}
                  >
                    {formatMoney(deal.total_price, deal.currency)}
                  </Text>
                  <View className="flex-row items-center justify-end gap-2 flex-1 min-w-0">
                    <View className="flex-row items-center gap-1 min-w-0 shrink">
                      <Icon name="people" size={14} color={colors.mutedForeground} />
                      <Text className="text-xs font-medium text-muted-foreground shrink">
                        {roleText}
                      </Text>
                    </View>
                    <Icon name="chevron" size={16} color={colors.mutedForeground} />
                  </View>
                </View>
              </Card>
            );
          })}
        </View>
      )}
    </Screen>
  );
}
