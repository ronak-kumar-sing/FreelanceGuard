import React, { useEffect, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { api, ApiError } from "../lib/api";
import { useSession } from "../lib/session";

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
    <View className="w-full bg-indigo-50 border-b border-indigo-200 px-4 py-2.5 gap-1.5">
      <View className="flex-row flex-wrap items-center justify-between gap-2">
        <Text className="text-xs font-medium text-indigo-950 flex-1 min-w-[200px]">
          Verify your email to create deals and accept contracts.
        </Text>
        <View className="flex-row flex-wrap items-center gap-2">
          <Pressable
            onPress={() => router.push("/inbox")}
            accessibilityRole="button"
            className="px-2.5 py-1 rounded-full bg-indigo-600 active:bg-indigo-700"
          >
            <Text className="text-xs font-semibold text-white">
              Open demo inbox
            </Text>
          </Pressable>
          <Pressable
            onPress={() => {
              void handleResend();
            }}
            disabled={sending}
            accessibilityRole="button"
            className={`px-2.5 py-1 rounded-full border border-indigo-300 bg-white ${
              sending ? "opacity-60" : "active:bg-indigo-100"
            }`}
          >
            <Text className="text-xs font-semibold text-indigo-800">
              {sending ? "Sending..." : "Resend email"}
            </Text>
          </Pressable>
          {sent ? (
            <Text className="text-xs font-semibold text-emerald-700">Sent.</Text>
          ) : null}
        </View>
      </View>
      {error ? (
        <Text className="text-xs font-medium text-rose-700">{error}</Text>
      ) : null}
    </View>
  );
}
