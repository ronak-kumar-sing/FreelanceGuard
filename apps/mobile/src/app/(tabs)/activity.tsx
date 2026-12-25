import React, { useCallback, useRef, useState } from "react";
import { View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import {
  Button,
  Card,
  EmptyState,
  ErrorBox,
  H1,
  IconButton,
  Loading,
  Muted,
  Screen,
  SectionTitle,
} from "@/components/ui";
import { Icon, type IconName } from "@/components/icon";
import { useSession } from "@/lib/session";
import { api, ApiError } from "@/lib/api";
import { DealDetailOut, EventOut } from "@/lib/types";
import { describeEvent, pendingActions } from "@/lib/activity";
import { colors } from "@/lib/theme";
import { Text } from "@/components/reusables/text";

interface PendingActionItem {
  dealId: string;
  dealTitle: string;
  text: string;
}

interface ActivityEventItem {
  ev: EventOut;
  deal: DealDetailOut;
}

interface EventVisual {
  icon: IconName;
  circle: string;
  color: string;
}

function getEventVisual(eventType: string): EventVisual {
  switch (eventType) {
    case "milestone_fund":
    case "milestone_approve":
    case "milestone_auto_release":
    case "milestone_resolve_pay":
    case "wallet_topped_up":
      return { icon: "money", circle: "bg-success-soft", color: colors.success };
    case "milestone_submit":
    case "submission_created":
      return { icon: "send", circle: "bg-accent", color: colors.primary };
    case "milestone_mark_ghosted":
      return { icon: "warning", circle: "bg-destructive-soft", color: colors.destructive };
    case "milestone_open_dispute":
      return { icon: "dispute", circle: "bg-destructive-soft", color: colors.destructive };
    case "contract_locked":
      return { icon: "lock", circle: "bg-accent", color: colors.primary };
    case "submission_checked":
    case "rescue_matched":
    case "breach_notice_drafted":
    case "rulebook_check_created":
    case "assistant_run_started":
      return { icon: "ai", circle: "bg-accent", color: colors.primary };
    default:
      return { icon: "history", circle: "bg-muted", color: colors.mutedForeground };
  }
}

export default function ActivityScreen() {
  const router = useRouter();
  const { user } = useSession();
  const requestIdRef = useRef(0);

  const [actions, setActions] = useState<PendingActionItem[]>([]);
  const [events, setEvents] = useState<ActivityEventItem[]>([]);
  const [hasLoaded, setHasLoaded] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [partialFailure, setPartialFailure] = useState<boolean>(false);

  const fetchActivity = useCallback(
    async (isRefresh = false) => {
      if (!user) return;
      const reqId = ++requestIdRef.current;

      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);
      setPartialFailure(false);

      try {
        const deals = await api<DealDetailOut[]>("/deals");
        if (requestIdRef.current !== reqId) return;

        const nextActions: PendingActionItem[] = [];
        for (const deal of deals) {
          const dealActions = pendingActions(deal, user.id);
          for (const act of dealActions) {
            nextActions.push({
              dealId: act.dealId,
              dealTitle: deal.title,
              text: act.text,
            });
          }
        }

        let anyFailed = false;
        const eventLists = await Promise.all(
          deals.map(async (deal) => {
            try {
              const dealEvents = await api<EventOut[]>(
                `/deals/${deal.id}/events`
              );
              return dealEvents.map((ev) => ({ ev, deal }));
            } catch {
              anyFailed = true;
              return [] as ActivityEventItem[];
            }
          })
        );

        if (requestIdRef.current !== reqId) return;

        const mergedEvents = eventLists
          .flat()
          .sort((a, b) => {
            const timeA = new Date(a.ev.created_at).getTime();
            const timeB = new Date(b.ev.created_at).getTime();
            if (timeB !== timeA) return timeB - timeA;
            return b.ev.seq - a.ev.seq;
          })
          .slice(0, 50);

        setActions(nextActions);
        setEvents(mergedEvents);
        setPartialFailure(anyFailed);
        setHasLoaded(true);
      } catch (err: unknown) {
        if (requestIdRef.current !== reqId) return;
        if (err instanceof ApiError) {
          setError(err.message);
        } else if (err instanceof Error) {
          setError(err.message);
        } else {
          setError("Failed to load activity.");
        }
      } finally {
        if (requestIdRef.current === reqId) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [user?.id]
  );

  useFocusEffect(
    useCallback(() => {
      void fetchActivity();
    }, [fetchActivity])
  );

  if (!user) {
    return null;
  }

  return (
    <Screen>
      <View className="flex-row items-center justify-between mb-6 flex-wrap gap-3">
        <H1 className="flex-1 min-w-0">Activity</H1>
        <View className="flex-row items-center gap-2 shrink-0">
          <IconButton
            icon="refresh"
            label="Refresh"
            onPress={() => fetchActivity(true)}
            loading={refreshing}
            disabled={refreshing}
          />
          <Button
            variant="secondary"
            onPress={() => router.push("/")}
            title="Deals"
          />
        </View>
      </View>

      {error && <ErrorBox message={error} className="mb-4" />}

      {loading && !hasLoaded ? (
        <Loading message="Loading activity..." />
      ) : (
        <View className="gap-6">
          <View>
            <SectionTitle
              title="Needs your action"
              icon="warning"
              className="mb-3"
            />
            {actions.length === 0 ? (
              <Card>
                <EmptyState icon="check" title="Nothing needs you right now." />
              </Card>
            ) : (
              <View className="gap-3">
                {actions.map((item, idx) => (
                  <Card
                    key={`${item.dealId}-${idx}`}
                    onPress={() => router.push(`/deals/${item.dealId}`)}
                  >
                    <View className="flex-row items-center gap-3">
                      <View className="w-8 h-8 rounded-full items-center justify-center shrink-0 bg-warning-soft">
                        <Icon name="warning" size={16} color={colors.warning} />
                      </View>
                      <View className="flex-1 min-w-0">
                        <Text className="text-base font-semibold text-foreground mb-0.5">
                          {item.text}
                        </Text>
                        <Muted>{item.dealTitle}</Muted>
                      </View>
                      <View className="shrink-0">
                        <Icon name="chevron" size={16} color={colors.mutedForeground} />
                      </View>
                    </View>
                  </Card>
                ))}
              </View>
            )}
          </View>

          <View>
            <SectionTitle
              title="Recent activity"
              icon="history"
              className="mb-3"
            />
            {partialFailure && (
              <Muted className="mb-3">
                Some activity could not be loaded.
              </Muted>
            )}
            {events.length === 0 ? (
              <Card>
                <Muted>No recent activity.</Muted>
              </Card>
            ) : (
              <View className="gap-3">
                {events.map(({ ev, deal }) => {
                  const dateObj = new Date(ev.created_at);
                  const timestamp = isNaN(dateObj.getTime())
                    ? ev.created_at
                    : dateObj.toLocaleString();
                  const visual = getEventVisual(ev.event_type);

                  return (
                    <Card
                      key={`${deal.id}-${ev.seq}`}
                      onPress={() => router.push(`/deals/${deal.id}`)}
                    >
                      <View className="flex-row items-center gap-3">
                        <View
                          className={`w-8 h-8 rounded-full items-center justify-center shrink-0 ${visual.circle}`}
                        >
                          <Icon
                            name={visual.icon}
                            size={16}
                            color={visual.color}
                          />
                        </View>
                        <View className="flex-1 min-w-0">
                          <Text className="text-sm font-medium text-foreground mb-1">
                            {describeEvent(ev, deal, user.id)}
                          </Text>
                          <View className="flex-row items-center justify-between flex-wrap gap-x-2 gap-y-0.5">
                            <Muted className="shrink">{deal.title}</Muted>
                            <Muted className="text-xs">{timestamp}</Muted>
                          </View>
                        </View>
                        <View className="shrink-0">
                          <Icon name="chevron" size={16} color={colors.mutedForeground} />
                        </View>
                      </View>
                    </Card>
                  );
                })}
              </View>
            )}
          </View>

          <Muted className="text-center mt-2">
            In-app notifications. Push notifications are not built yet.
          </Muted>
        </View>
      )}
    </Screen>
  );
}
