import React, { useCallback, useState } from "react";
import { Text, View } from "react-native";
import { useFocusEffect, useLocalSearchParams } from "expo-router";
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
import { BalancesOut, DealDetailOut, EventOut } from "../../lib/types";
import { formatDate, formatMoney } from "../../lib/format";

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

export default function DealDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user } = useSession();

  const [deal, setDeal] = useState<DealDetailOut | null>(null);
  const [balances, setBalances] = useState<BalancesOut | null>(null);
  const [verify, setVerify] = useState<Record<string, boolean> | null>(null);
  const [events, setEvents] = useState<EventOut[] | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadDealData = useCallback(
    async (isRefresh = false) => {
      if (!id) return;
      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);

      try {
        const [dealRes, balancesRes, verifyRes, eventsRes] = await Promise.all([
          api<DealDetailOut>(`/deals/${id}`, { userId: user.id }),
          api<BalancesOut>(`/deals/${id}/balances`, { userId: user.id }),
          api<Record<string, boolean>>(`/deals/${id}/events/verify`, {
            userId: user.id,
          }),
          api<EventOut[]>(`/deals/${id}/events`, { userId: user.id }),
        ]);

        setDeal(dealRes);
        setBalances(balancesRes);
        setVerify(verifyRes);
        setEvents(eventsRes);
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
    [id, user.id]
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

  const lockedVersionText =
    deal.locked_version_number !== null
      ? `v${deal.locked_version_number}`
      : "Not locked yet";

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
              {role}
            </Text>
          </View>
        </View>
      </Card>

      {/* Money card */}
      {balances && (
        <Card className="mb-4">
          <H2 className="mb-3">Money</H2>
          <View className="flex-row flex-wrap justify-between gap-4">
            <View className="flex-1 min-w-[120px]">
              <Muted>Client wallet</Muted>
              <Text className="text-base font-bold text-slate-900 mt-1">
                {formatMoney(balances.client_wallet, balances.currency)}
              </Text>
            </View>
            <View className="flex-1 min-w-[120px]">
              <Muted>Escrow</Muted>
              <Text className="text-base font-bold text-slate-900 mt-1">
                {formatMoney(totalEscrow, balances.currency)}
              </Text>
            </View>
            <View className="flex-1 min-w-[120px]">
              <Muted>Freelancer wallet</Muted>
              <Text className="text-base font-bold text-slate-900 mt-1">
                {formatMoney(balances.freelancer_wallet, balances.currency)}
              </Text>
            </View>
          </View>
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
                  {/* M9-02: milestone actions */}
                </Card>
              );
            })}
          </View>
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
      </Card>
    </Screen>
  );
}
