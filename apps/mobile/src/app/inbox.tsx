import React, { useCallback, useEffect, useState } from "react";
import { Pressable, View } from "react-native";
import { Link, useFocusEffect, useRouter } from "expo-router";
import { Icon } from "@/components/icon";
import { Text } from "@/components/reusables/text";
import { colors } from "@/lib/theme";
import {
  Button,
  Card,
  EmptyState,
  ErrorBox,
  H1,
  ListGroup,
  Loading,
  Muted,
  Screen,
} from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useSession } from "../lib/session";
import { OutboxEmailOut, UserOut, VerifyEmailIn } from "../lib/types";

function formatMessageDate(iso: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function extractVerifyToken(body: string): string | null {
  const match = body.match(/\/verify-email\?token=([^\s"'<>]+)/);
  if (!match || !match[1]) {
    return null;
  }
  try {
    return decodeURIComponent(match[1]);
  } catch {
    return match[1];
  }
}

export default function InboxScreen() {
  const router = useRouter();
  const { user, refreshUser } = useSession();

  const [messages, setMessages] = useState<OutboxEmailOut[] | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [outboxOff, setOutboxOff] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [verifyingId, setVerifyingId] = useState<string | null>(null);
  const [verifiedId, setVerifiedId] = useState<string | null>(null);
  const [verifyErrors, setVerifyErrors] = useState<Record<string, string>>({});

  const fetchOutbox = useCallback(
    async (isRefresh = false) => {
      if (!user) return;
      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);
      setOutboxOff(false);

      try {
        const data = await api<OutboxEmailOut[]>("/auth/outbox");
        setMessages(data);
      } catch (err: unknown) {
        if (err instanceof ApiError && err.status === 404) {
          setOutboxOff(true);
          setMessages(null);
        } else if (err instanceof ApiError || err instanceof Error) {
          setError(err.message);
        } else {
          setError("Failed to load demo inbox.");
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
      void fetchOutbox();
    }, [fetchOutbox])
  );

  useEffect(() => {
    setVerifiedId(null);
    setVerifyErrors({});
    void fetchOutbox();
  }, [user?.id, fetchOutbox]);

  if (!user) {
    return null;
  }

  const handleVerify = async (messageId: string, token: string) => {
    if (verifyingId) return;
    setVerifyingId(messageId);
    setVerifyErrors((prev) => ({ ...prev, [messageId]: "" }));

    const payload: VerifyEmailIn = { token };
    try {
      await api<UserOut>("/auth/verify-email", {
        method: "POST",
        json: payload,
      });
      await refreshUser();
      setVerifiedId(messageId);
    } catch (err: unknown) {
      const msg =
        err instanceof ApiError || err instanceof Error
          ? err.message
          : "Failed to verify email.";
      setVerifyErrors((prev) => ({ ...prev, [messageId]: msg }));
    } finally {
      setVerifyingId(null);
    }
  };

  return (
    <Screen>
      <View className="flex-row items-center justify-between mb-6 flex-wrap gap-3">
        <H1>Demo inbox</H1>
        <View className="flex-row items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            onPress={() => {
              void fetchOutbox(true);
            }}
            loading={refreshing}
            disabled={refreshing || verifyingId !== null}
            title="Refresh"
          />
          <Button
            variant="secondary"
            size="sm"
            onPress={() => router.push("/")}
            title="Deals"
          />
        </View>
      </View>

      <View className="bg-accent border border-primary/20 rounded-xl p-3.5 mb-6 flex-row items-center gap-2.5">
        <Icon name="inbox" size={16} color={colors.primary} />
        <Text className="text-xs font-medium text-primary flex-1">
          Demo only: FreelanceGuard does not send real email. Messages are kept
          here.
        </Text>
      </View>

      {error ? <ErrorBox message={error} className="mb-6" /> : null}

      {loading && !messages && !outboxOff ? (
        <Loading message="Loading messages..." />
      ) : outboxOff ? (
        <Card>
          <Text className="text-sm text-foreground font-medium">
            The demo inbox is off on this server.
          </Text>
        </Card>
      ) : messages && messages.length === 0 ? (
        <Card>
          <EmptyState icon="inbox" title="No messages yet.">
            <Button
              variant="secondary"
              size="sm"
              onPress={() => {
                void fetchOutbox(true);
              }}
              loading={refreshing}
              title="Refresh"
            />
          </EmptyState>
        </Card>
      ) : (
        <ListGroup>
          {messages?.map((msg) => {
            const token = extractVerifyToken(msg.body);
            const isVerifiedHere = verifiedId === msg.id;
            const verifyError = verifyErrors[msg.id];

            return (
              <View key={msg.id} className="p-4 gap-3">
                <View className="flex-row items-start justify-between gap-2 flex-wrap">
                  <Text className="text-sm font-semibold text-foreground flex-1 min-w-0">
                    {msg.subject}
                  </Text>
                  <Muted className="text-xs shrink-0">
                    {formatMessageDate(msg.created_at)}
                  </Muted>
                </View>

                <Text
                  selectable
                  className="text-sm text-foreground leading-relaxed"
                >
                  {msg.body}
                </Text>

                {verifyError ? <ErrorBox message={verifyError} /> : null}

                {token ? (
                  isVerifiedHere ? (
                    <View className="bg-success-soft border border-success/20 rounded-xl p-3.5 flex-row flex-wrap items-center justify-between gap-3">
                      <View className="flex-row items-center gap-2">
                        <Icon name="check" size={16} color={colors.success} />
                        <Text className="text-sm font-semibold text-success">
                          Email verified.
                        </Text>
                      </View>
                      <Link href="/" asChild>
                        <Pressable
                          accessibilityRole="link"
                          className="min-h-11 justify-center px-2 active:opacity-75"
                        >
                          <Text className="text-sm font-semibold text-primary">
                            Deals
                          </Text>
                        </Pressable>
                      </Link>
                    </View>
                  ) : (
                    <View className="pt-2 border-t border-border items-start">
                      <Button
                        variant="primary"
                        size="sm"
                        onPress={() => {
                          void handleVerify(msg.id, token);
                        }}
                        loading={verifyingId === msg.id}
                        disabled={verifyingId !== null}
                        title="Verify my email"
                      />
                    </View>
                  )
                ) : null}
              </View>
            );
          })}
        </ListGroup>
      )}
    </Screen>
  );
}
