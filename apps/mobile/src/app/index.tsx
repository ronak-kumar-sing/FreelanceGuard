import React, { useCallback, useState } from "react";
import { Text, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import {
  Badge,
  Button,
  Card,
  ErrorBox,
  H1,
  Loading,
  Muted,
  Screen,
} from "../components/ui";
import { useSession } from "../lib/session";
import { api, ApiError } from "../lib/api";
import { DealDetailOut } from "../lib/types";
import { formatMoney } from "../lib/format";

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

  return (
    <Screen>
      <View className="flex-row items-center justify-between mb-6 flex-wrap gap-3">
        <H1>Deals</H1>
        <View className="flex-row items-center gap-2">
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

      {loading && !deals ? (
        <Loading message="Loading deals..." />
      ) : deals && deals.length === 0 ? (
        <Card className="items-center py-12 gap-4">
          <Text className="text-base text-slate-600 font-medium">
            No deals yet.
          </Text>
          <View className="flex-row items-center gap-2">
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
                  <View className="flex-1">
                    <Text className="text-base font-bold text-slate-900 mb-1">
                      {deal.title}
                    </Text>
                    <Muted>
                      {deal.country} · {deal.currency} · {milestoneText}
                    </Muted>
                  </View>
                  <Badge status={deal.status} />
                </View>
                <View className="flex-row items-center justify-between pt-3 border-t border-slate-100 mt-1">
                  <Text className="text-sm font-semibold text-slate-900">
                    {formatMoney(deal.total_price, deal.currency)}
                  </Text>
                  <Text className="text-xs font-medium text-slate-500">
                    {roleText}
                  </Text>
                </View>
              </Card>
            );
          })}
        </View>
      )}
    </Screen>
  );
}
