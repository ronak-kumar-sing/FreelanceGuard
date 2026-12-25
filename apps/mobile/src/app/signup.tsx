import React, { useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Link, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Icon } from "@/components/icon";
import { Text } from "@/components/reusables/text";
import { Button, Card, ErrorBox, H2, Input, Label, Muted } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useSession } from "@/lib/session";
import { colors } from "@/lib/theme";
import { cn } from "@/lib/utils";

export default function SignupScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const { signup } = useSession();

  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSignup = async () => {
    if (submitting) return;
    setSubmitting(true);
    setError(null);

    try {
      await signup(email.trim(), displayName.trim(), password);
      router.replace("/");
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to create account.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ScrollView
      className="flex-1 bg-background"
      contentContainerClassName="pb-16"
    >
      <View
        className="w-full bg-ink rounded-b-3xl px-6 pb-8 items-center"
        style={{ paddingTop: insets.top + 24 }}
      >
        <View className="w-full max-w-[480px] items-center gap-2">
          <Icon name="shield" size={36} color={colors.brassBright} />
          <Text
            role="heading"
            className="text-[26px] leading-8 font-bold tracking-tight text-ink-foreground text-center"
          >
            FreelanceGuard
          </Text>
          <Text className="text-sm text-ink-muted text-center">
            Contracts and escrow for freelance work.
          </Text>
        </View>
      </View>

      <View className="w-full items-center px-4 pt-6 sm:px-6 sm:pt-8">
        <View className="w-full max-w-[480px]">
          <Card className="gap-4">
            <H2>Create account</H2>

            <View className="gap-1.5">
              <Label nativeID="signup-email-label">Email</Label>
              <Input
                aria-labelledby="signup-email-label"
                value={email}
                onChangeText={setEmail}
                placeholder="you@example.com"
                autoCapitalize="none"
                autoCorrect={false}
                keyboardType="email-address"
                autoComplete="email"
                textContentType="emailAddress"
                editable={!submitting}
                className={cn("h-12 sm:h-12 rounded-xl bg-card shadow-none")}
              />
            </View>

            <View className="gap-1.5">
              <Label nativeID="signup-display-name-label">Display name</Label>
              <Input
                aria-labelledby="signup-display-name-label"
                value={displayName}
                onChangeText={setDisplayName}
                placeholder="Your name"
                autoCapitalize="words"
                autoComplete="name"
                textContentType="name"
                editable={!submitting}
                className={cn("h-12 sm:h-12 rounded-xl bg-card shadow-none")}
              />
            </View>

            <View className="gap-1.5">
              <Label nativeID="signup-password-label">Password</Label>
              <Input
                aria-labelledby="signup-password-label"
                value={password}
                onChangeText={setPassword}
                placeholder="Password"
                secureTextEntry
                autoCapitalize="none"
                autoCorrect={false}
                autoComplete="new-password"
                textContentType="newPassword"
                editable={!submitting}
                onSubmitEditing={() => {
                  void handleSignup();
                }}
                className={cn("h-12 sm:h-12 rounded-xl bg-card shadow-none")}
              />
              <Muted className="text-xs">
                10 or more characters, not a common password
              </Muted>
            </View>

            {error ? <ErrorBox message={error} /> : null}

            <Button
              variant="primary"
              onPress={() => {
                void handleSignup();
              }}
              loading={submitting}
              disabled={submitting}
              title="Create account"
            />

            <View className="pt-2 border-t border-border items-center">
              <Link href="/login" asChild>
                <Pressable
                  disabled={submitting}
                  accessibilityRole="link"
                  className="min-h-11 justify-center px-3 active:opacity-75"
                >
                  <Text className="text-sm font-semibold text-primary">
                    Already have an account? Log in
                  </Text>
                </Pressable>
              </Link>
            </View>
          </Card>
        </View>
      </View>
    </ScrollView>
  );
}
