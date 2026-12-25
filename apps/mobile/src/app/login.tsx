import React, { useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, View } from "react-native";
import { Link, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Icon } from "@/components/icon";
import { Text } from "@/components/reusables/text";
import {
  Button,
  Card,
  ErrorBox,
  H2,
  Input,
  Label,
  ListGroup,
  ListRow,
  SectionTitle,
} from "@/components/ui";
import { ApiError } from "@/lib/api";
import { formatDemoUserLabel } from "@/lib/demo-users";
import { useSession } from "@/lib/session";
import { colors } from "@/lib/theme";
import { cn } from "@/lib/utils";

export default function LoginScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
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
        <View className="w-full max-w-[480px] gap-6">
          <Card className="gap-4">
            <H2>Log in</H2>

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
                className={cn("h-12 sm:h-12 rounded-xl bg-card shadow-none")}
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
                className={cn("h-12 sm:h-12 rounded-xl bg-card shadow-none")}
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
                  accessibilityRole="link"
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
            <View className="gap-3">
              <SectionTitle title="Demo accounts (fake data)" />
              <ListGroup>
                {config.demo_users.map((demoUser) => (
                  <ListRow
                    key={demoUser.id}
                    title={formatDemoUserLabel(
                      demoUser.display_name,
                      demoUser.role_label
                    )}
                    onPress={() => {
                      if (isBusy) return;
                      void handleDemoLogin(
                        demoUser.id,
                        demoUser.display_name,
                        demoUser.role_label
                      );
                    }}
                    right={
                      demoLoadingId === demoUser.id ? (
                        <ActivityIndicator
                          size="small"
                          color={colors.primary}
                        />
                      ) : undefined
                    }
                  />
                ))}
              </ListGroup>
            </View>
          ) : null}
        </View>
      </View>
    </ScrollView>
  );
}
