import React, { useEffect, useState } from "react";
import { View } from "react-native";
import { useRouter } from "expo-router";
import { api, ApiError } from "../lib/api";
import { useSession } from "../lib/session";
import { Text } from "@/components/reusables/text";
import { Button } from "@/components/ui";

export function VerifyBanner() {
  const { user } = useSession();
  const router = useRouter();

  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setSending(false);
    setSent(false);
    setError(null);
  }, [user?.id]);

  if (!user || user.emailVerified) {
    return null;
  }

  const handleResend = async () => {
    if (sending) return;
    setSending(true);
    setError(null);

    try {
      await api<void>("/auth/resend-verification", { method: "POST" });
      setSent(true);
    } catch (err: unknown) {
      if (err instanceof ApiError || err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to resend verification email.");
      }
    } finally {
      setSending(false);
    }
  };

  return (
    <View className="w-full bg-accent border-b border-border px-4 py-2.5 gap-1.5">
      <View className="flex-row flex-wrap items-center justify-between gap-2">
        <Text className="text-xs font-medium text-primary flex-1 min-w-[200px]">
          Verify your email to create deals and accept contracts.
        </Text>
        <View className="flex-row flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="primary"
            title="Open demo inbox"
            onPress={() => router.push("/inbox")}
          />
          <Button
            size="sm"
            variant="secondary"
            title={sending ? "Sending..." : "Resend email"}
            disabled={sending}
            onPress={() => {
              void handleResend();
            }}
          />
          {sent ? (
            <Text className="text-xs font-semibold text-success">Sent.</Text>
          ) : null}
        </View>
      </View>
      {error ? (
        <Text className="text-xs font-medium text-destructive">{error}</Text>
      ) : null}
    </View>
  );
}
