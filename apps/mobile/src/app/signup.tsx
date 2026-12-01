import React, { useState } from "react";
import { Pressable, Text, TextInput, View } from "react-native";
import { Link, useRouter } from "expo-router";
import { Button, Card, ErrorBox, H1, Muted, Screen } from "../components/ui";
import { ApiError } from "../lib/api";
import { useSession } from "../lib/session";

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
        <View>
          <Text className="text-xs font-semibold text-slate-700 mb-1">
            Email
          </Text>
          <TextInput
            value={email}
            onChangeText={setEmail}
            placeholder="you@example.com"
            autoCapitalize="none"
            autoCorrect={false}
            keyboardType="email-address"
            autoComplete="email"
            textContentType="emailAddress"
            editable={!submitting}
            className="bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900"
          />
        </View>

        <View>
          <Text className="text-xs font-semibold text-slate-700 mb-1">
            Display name
          </Text>
          <TextInput
            value={displayName}
            onChangeText={setDisplayName}
            placeholder="Your name"
            autoCapitalize="words"
            autoComplete="name"
            textContentType="name"
            editable={!submitting}
            className="bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900"
          />
        </View>

        <View>
          <Text className="text-xs font-semibold text-slate-700 mb-1">
            Password
          </Text>
          <TextInput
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
            className="bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900"
          />
          <Muted className="text-xs mt-1">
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

        <View className="pt-2 border-t border-slate-100 items-center">
          <Link href="/login" asChild>
            <Pressable disabled={submitting}>
              <Text className="text-sm font-semibold text-indigo-600">
                Already have an account? Log in
              </Text>
            </Pressable>
          </Link>
        </View>
      </Card>
    </Screen>
  );
}
