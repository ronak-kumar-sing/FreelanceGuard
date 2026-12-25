import React, { useCallback, useRef, useState } from "react";
import { Pressable, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import {
  Button,
  Card,
  ErrorBox,
  H1,
  H2,
  Loading,
  Muted,
  Screen,
} from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useSession } from "../lib/session";
import { UsageSummaryOut } from "../lib/types";
import { Text } from "@/components/reusables/text";

const PERIOD_OPTIONS = [7, 30, 90] as const;
type PeriodDays = (typeof PERIOD_OPTIONS)[number];

function formatFeatureName(feature: string): string {
  const cleaned = feature.replace(/[_-]+/g, " ").trim();
  if (!cleaned) return feature;
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
}

function formatSeconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)}s`;
}

function formatMicroUsd(microUsd: number): string {
  return `$${(microUsd / 1_000_000).toFixed(4)}`;
}

function formatCount(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}

export default function AdminUsageScreen() {
  const router = useRouter();
  const { user } = useSession();

  const [days, setDays] = useState<PeriodDays>(30);
  const [summary, setSummary] = useState<UsageSummaryOut | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const requestSeqRef = useRef<number>(0);

  const userId = user?.id ?? null;
  const isAdmin = user?.isAdmin ?? false;

  const fetchUsage = useCallback(
    async (isRefresh = false) => {
      if (!userId || !isAdmin) {
        setLoading(false);
        setRefreshing(false);
        return;
      }

      const seq = ++requestSeqRef.current;
      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);

      try {
        const data = await api<UsageSummaryOut>(`/admin/ai-usage?days=${days}`);
        if (seq === requestSeqRef.current) {
          setSummary(data);
        }
      } catch (err: unknown) {
        if (seq !== requestSeqRef.current) return;
        if (err instanceof ApiError || err instanceof Error) {
          setError(err.message);
        } else {
          setError("Failed to load AI usage.");
        }
      } finally {
        if (seq === requestSeqRef.current) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [days, userId, isAdmin]
  );

  useFocusEffect(
    useCallback(() => {
      void fetchUsage(false);
    }, [fetchUsage])
  );

  if (!user) {
    return null;
  }

  if (!user.isAdmin) {
    return (
      <Screen>
        <View className="flex-row items-center justify-between mb-6 flex-wrap gap-3">
          <H1>AI usage</H1>
          <Button
            variant="secondary"
            onPress={() => router.push("/")}
            title="Deals"
          />
        </View>
        <Card>
          <Text className="text-base text-foreground font-medium">
            Admins only.
          </Text>
        </Card>
      </Screen>
    );
  }

  return (
    <Screen>
      <View className="flex-row items-center justify-between mb-4 flex-wrap gap-3">
        <H1>AI usage</H1>
        <View className="flex-row items-center gap-2">
          <Button
            variant="secondary"
            onPress={() => {
              void fetchUsage(true);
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

      <View className="flex-row items-center gap-2 mb-5 flex-wrap">
        {PERIOD_OPTIONS.map((option) => {
          const isActive = days === option;
          return (
            <Pressable
              key={option}
              onPress={() => setDays(option)}
              accessibilityRole="button"
              accessibilityState={{ selected: isActive }}
              className={`px-3.5 py-1.5 rounded-full border ${
                isActive
                  ? "bg-primary border-primary"
                  : "bg-card border-input active:bg-accent"
              }`}
            >
              <Text
                className={`text-xs font-semibold ${
                  isActive ? "text-primary-foreground" : "text-foreground"
                }`}
              >
                {option} days
              </Text>
            </Pressable>
          );
        })}
      </View>

      {error ? <ErrorBox message={error} className="mb-4" /> : null}

      {loading ? (
        <Loading message="Loading AI usage..." />
      ) : summary && summary.total_runs === 0 ? (
        <Card className="items-center py-12">
          <Text className="text-base text-muted-foreground font-medium">
            No AI runs in this period.
          </Text>
        </Card>
      ) : summary ? (
        <View className="gap-5">
          <Card className="gap-4">
            <H2>Totals ({days} days)</H2>
            <View className="flex-row flex-wrap gap-3">
              <View className="flex-1 min-w-[130px] bg-muted rounded-lg p-3 border border-border gap-1">
                <Text className="text-xs font-medium text-muted-foreground">
                  Total AI runs
                </Text>
                <Text className="text-xl font-bold text-foreground">
                  {formatCount(summary.total_runs)}
                </Text>
              </View>

              <View className="flex-1 min-w-[130px] bg-muted rounded-lg p-3 border border-border gap-1">
                <Text className="text-xs font-medium text-muted-foreground">
                  Actual cost
                </Text>
                <Text className="text-xl font-bold text-foreground">
                  {summary.total_cost_display}
                </Text>
                {summary.total_cost_micro_usd === 0 ? (
                  <Text className="text-xs font-medium text-success">
                    Local model: free
                  </Text>
                ) : null}
              </View>

              <View className="flex-1 min-w-[130px] bg-muted rounded-lg p-3 border border-border gap-1">
                <Text className="text-xs font-medium text-muted-foreground">
                  Reference cost (paid)
                </Text>
                <Text className="text-xl font-bold text-foreground">
                  {summary.total_reference_cost_display}
                </Text>
              </View>

              <View className="flex-1 min-w-[130px] bg-muted rounded-lg p-3 border border-border gap-1">
                <Text className="text-xs font-medium text-muted-foreground">
                  Reference cost / deal
                </Text>
                <Text className="text-xl font-bold text-foreground">
                  {summary.reference_cost_per_deal_display}
                </Text>
                <Text className="text-xs text-muted-foreground">
                  {formatCount(summary.deals_with_ai)}{" "}
                  {summary.deals_with_ai === 1 ? "deal" : "deals"} with AI
                </Text>
              </View>
            </View>
          </Card>

          <View className="gap-3">
            <H2>By feature</H2>
            {summary.features.map((item) => {
              const okPercent = Math.round(item.ok_rate * 100);
              const refCostPerRunMicroUsd =
                item.runs > 0 ? item.reference_cost_micro_usd / item.runs : 0;

              return (
                <Card key={item.feature} className="gap-3">
                  <View className="flex-row items-center justify-between gap-2 flex-wrap">
                    <Text className="text-base font-bold text-foreground">
                      {formatFeatureName(item.feature)}
                    </Text>
                    <Text className="text-xs font-semibold text-primary bg-accent border border-primary/20 px-2.5 py-0.5 rounded-full">
                      {formatMicroUsd(refCostPerRunMicroUsd)} / run
                    </Text>
                  </View>

                  <View className="flex-row flex-wrap gap-y-2.5 gap-x-4 pt-2 border-t border-border">
                    <View className="min-w-[90px] flex-1 gap-0.5">
                      <Text className="text-xs text-muted-foreground">Runs</Text>
                      <Text className="text-sm font-semibold text-foreground">
                        {formatCount(item.runs)}
                      </Text>
                    </View>

                    <View className="min-w-[90px] flex-1 gap-0.5">
                      <Text className="text-xs text-muted-foreground">OK rate</Text>
                      <Text className="text-sm font-semibold text-foreground">
                        {okPercent}%
                      </Text>
                    </View>

                    <View className="min-w-[120px] flex-1 gap-0.5">
                      <Text className="text-xs text-muted-foreground">
                        p50 / p95 latency
                      </Text>
                      <Text className="text-sm font-semibold text-foreground">
                        {formatSeconds(item.latency_p50_ms)} /{" "}
                        {formatSeconds(item.latency_p95_ms)}
                      </Text>
                    </View>

                    <View className="min-w-[130px] flex-1 gap-0.5">
                      <Text className="text-xs text-muted-foreground">
                        Avg tokens (in / out)
                      </Text>
                      <Text className="text-sm font-semibold text-foreground">
                        {formatCount(item.avg_input_tokens)} /{" "}
                        {formatCount(item.avg_output_tokens)}
                      </Text>
                    </View>
                  </View>
                </Card>
              );
            })}
          </View>
        </View>
      ) : null}

      <Muted className="mt-6 text-xs leading-relaxed">
        {
          "Measured from the ai_runs table. 'Reference' is what the same tokens would cost on a paid model; FreelanceGuard runs on a free local model."
        }
      </Muted>
    </Screen>
  );
}
