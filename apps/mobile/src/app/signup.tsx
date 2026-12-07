import React, { useState } from "react";
import { Pressable, View } from "react-native";
import { Link, useRouter } from "expo-router";
import { Input } from "@/components/reusables/input";
import { Label } from "@/components/reusables/label";
import { Text } from "@/components/reusables/text";
import { Button, Card, ErrorBox, H1, Muted, Screen } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";

export default function SignupScreen() {
  const router = useRouter();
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
    <Screen className="max-w-[480px]">
      <View className="mb-6">
        <H1>Create account</H1>
      </View>

      <Card className="gap-4">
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
            className={cn("h-11 sm:h-11 rounded-xl")}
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
            className={cn("h-11 sm:h-11 rounded-xl")}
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
            className={cn("h-11 sm:h-11 rounded-xl")}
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
              className="min-h-11 justify-center px-3 active:opacity-75"
            >
              <Text className="text-sm font-semibold text-primary">
                Already have an account? Log in
              </Text>
            </Pressable>
          </Link>
        </View>
      </Card>
    </Screen>
  );
}
