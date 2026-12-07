import React, { useState } from "react";
import { Pressable, View } from "react-native";
import { Link, useRouter } from "expo-router";
import { Input } from "@/components/reusables/input";
import { Label } from "@/components/reusables/label";
import { Text } from "@/components/reusables/text";
import { Button, Card, ErrorBox, H1, H2, Screen } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { formatDemoUserLabel } from "@/lib/demo-users";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";

export default function LoginScreen() {
  const router = useRouter();
  const { config, login, demoLogin } = useSession();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [demoLoadingId, setDemoLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const isBusy = submitting || demoLoadingId !== null;

  const handleLogin = async () => {
    if (isBusy) return;
    if (!email.trim() || !password) {
      setError("Enter your email and password");
      return;
    }

    setSubmitting(true);
    setError(null);

    try {
      await login(email.trim(), password);
      router.replace("/");
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to log in.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleDemoLogin = async (
    userId: string,
    displayName: string,
    roleLabel: string
  ) => {
    if (isBusy) return;
    setDemoLoadingId(userId);
    setError(null);

    try {
      await demoLogin(userId, displayName, roleLabel);
      router.replace("/");
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to log in as demo user.");
      }
    } finally {
      setDemoLoadingId(null);
    }
  };

  const showDemoCard =
    Boolean(config?.demo_login) && (config?.demo_users?.length ?? 0) > 0;

  return (
    <Screen className="max-w-[480px]">
      <View className="mb-6">
        <H1>Log in to FreelanceGuard</H1>
      </View>

      <Card className="mb-6 gap-4">
        <View className="gap-1.5">
          <Label nativeID="login-email-label">Email</Label>
          <Input
            aria-labelledby="login-email-label"
            value={email}
            onChangeText={setEmail}
            placeholder="you@example.com"
            autoCapitalize="none"
            autoCorrect={false}
            keyboardType="email-address"
            autoComplete="email"
            textContentType="emailAddress"
            editable={!isBusy}
            className={cn("h-11 sm:h-11 rounded-xl")}
          />
        </View>

        <View className="gap-1.5">
          <Label nativeID="login-password-label">Password</Label>
          <Input
            aria-labelledby="login-password-label"
            value={password}
            onChangeText={setPassword}
            placeholder="Password"
            secureTextEntry
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete="password"
            textContentType="password"
            editable={!isBusy}
            onSubmitEditing={() => {
              void handleLogin();
            }}
            className={cn("h-11 sm:h-11 rounded-xl")}
          />
        </View>

        {error ? <ErrorBox message={error} /> : null}

        <Button
          variant="primary"
          onPress={() => {
            void handleLogin();
          }}
          loading={submitting}
          disabled={isBusy}
          title="Log in"
        />

        <View className="pt-2 border-t border-border items-center">
          <Link href="/signup" asChild>
            <Pressable
              disabled={isBusy}
              className="min-h-11 justify-center px-3 active:opacity-75"
            >
              <Text className="text-sm font-semibold text-primary">
                New here? Create an account
              </Text>
            </Pressable>
          </Link>
        </View>
      </Card>

      {showDemoCard && config ? (
        <Card className="gap-3">
          <H2>Demo accounts (fake data)</H2>
          <View className="gap-2">
            {config.demo_users.map((demoUser) => (
              <Button
                key={demoUser.id}
                variant="secondary"
                loading={demoLoadingId === demoUser.id}
                disabled={isBusy}
                onPress={() => {
                  void handleDemoLogin(
                    demoUser.id,
                    demoUser.display_name,
                    demoUser.role_label
                  );
                }}
                title={formatDemoUserLabel(
                  demoUser.display_name,
                  demoUser.role_label
                )}
              />
            ))}
          </View>
        </Card>
      ) : null}
    </Screen>
  );
}
