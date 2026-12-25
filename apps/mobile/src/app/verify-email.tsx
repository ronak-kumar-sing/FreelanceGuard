import React, { useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Link, useLocalSearchParams } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Icon } from "@/components/icon";
import { Text } from "@/components/reusables/text";
import { colors } from "@/lib/theme";
import { Card, ErrorBox, H1, Loading } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useSession } from "../lib/session";
import { UserOut, VerifyEmailIn } from "../lib/types";

export default function VerifyEmailScreen() {
  const params = useLocalSearchParams<{ token?: string | string[] }>();
  const insets = useSafeAreaInsets();
  const rawToken = params.token;
  const token = Array.isArray(rawToken) ? rawToken[0] : rawToken;

  const { user, refreshUser } = useSession();
  const userRef = useRef(user);
  userRef.current = user;
  const refreshUserRef = useRef(refreshUser);
  refreshUserRef.current = refreshUser;

  const [verifying, setVerifying] = useState<boolean>(true);
  const [verified, setVerified] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    const verify = async () => {
      if (!token) {
        if (!cancelled) {
          setError("Missing verification token.");
          setVerifying(false);
        }
        return;
      }

      setVerifying(true);
      setVerified(false);
      setError(null);

      const payload: VerifyEmailIn = { token };
      try {
        await api<UserOut>("/auth/verify-email", {
          method: "POST",
          json: payload,
        });
        if (cancelled) return;
        setVerified(true);
        if (userRef.current) {
          try {
            await refreshUserRef.current();
          } catch {
            // Keep verified status visible even if session refresh fails
          }
        }
      } catch (err: unknown) {
        if (cancelled) return;
        if (err instanceof ApiError || err instanceof Error) {
          setError(err.message);
        } else {
          setError("Failed to verify email.");
        }
      } finally {
        if (!cancelled) {
          setVerifying(false);
        }
      }
    };

    void verify();

    return () => {
      cancelled = true;
    };
  }, [token]);

  return (
    <ScrollView
      className="flex-1 bg-background"
      contentContainerClassName="items-center px-4 sm:px-6"
    >
      <View
        className="w-full max-w-[480px] pb-16"
        style={{ paddingTop: insets.top + 24 }}
      >
        <View className="mb-6">
          <H1>Verify email</H1>
        </View>

        <Card className="gap-4">
          {verifying ? (
            <Loading message="Verifying email..." />
          ) : verified ? (
            <View className="gap-3">
              <View className="bg-success-soft border border-success/20 rounded-xl p-4 flex-row items-center gap-2.5">
                <Icon name="check" size={18} color={colors.success} />
                <Text className="text-sm font-semibold text-success flex-1">
                  Email verified.
                </Text>
              </View>
              <View className="items-start">
                <Link href={user ? "/" : "/login"} asChild>
                  <Pressable
                    accessibilityRole="link"
                    className="min-h-11 justify-center px-1 active:opacity-75"
                  >
                    <Text className="text-sm font-semibold text-primary">
                      {user ? "Back to Deals" : "Log in"}
                    </Text>
                  </Pressable>
                </Link>
              </View>
            </View>
          ) : (
            <View className="gap-3">
              <ErrorBox message={error ?? "Verification failed."} />
              <View className="items-start">
                <Link href={user ? "/" : "/login"} asChild>
                  <Pressable
                    accessibilityRole="link"
                    className="min-h-11 justify-center px-1 active:opacity-75"
                  >
                    <Text className="text-sm font-semibold text-primary">
                      {user ? "Back to Deals" : "Log in"}
                    </Text>
                  </Pressable>
                </Link>
              </View>
            </View>
          )}
        </Card>
      </View>
    </ScrollView>
  );
}
