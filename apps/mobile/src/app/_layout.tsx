import "../tailwind.css";
import React from "react";
import { ActivityIndicator, View } from "react-native";
import { useFonts } from "expo-font";
import { Manrope_400Regular } from "@expo-google-fonts/manrope/400Regular";
import { Manrope_500Medium } from "@expo-google-fonts/manrope/500Medium";
import { Manrope_600SemiBold } from "@expo-google-fonts/manrope/600SemiBold";
import { Manrope_700Bold } from "@expo-google-fonts/manrope/700Bold";
import { Redirect, Stack, useSegments } from "expo-router";
import { SessionProvider, useSession } from "../lib/session";
import { UserSwitcher } from "../components/user-switcher";
import { DemoBanner } from "../components/demo-banner";
import { VerifyBanner } from "../components/verify-banner";
import { colors } from "@/lib/theme";

function RootNavigator() {
  const { user, ready } = useSession();
  const segments = useSegments();

  if (!ready) {
    return (
      <View className="flex-1 items-center justify-center bg-muted">
        <ActivityIndicator size="large" color={colors.primary} />
      </View>
    );
  }

  const firstSegment: string | undefined = segments[0];
  const isLoginRoute = firstSegment === "login";
  const isAuthRoute =
    isLoginRoute ||
    firstSegment === "signup" ||
    firstSegment === "verify-email";

  return (
    <Stack
      screenLayout={({ children }) => {
        if (!user && !isAuthRoute) {
          return <Redirect href="/login" />;
        }
        if (user && isLoginRoute) {
          return <Redirect href="/" />;
        }
        return (
          <View style={{ flex: 1 }}>
            <UserSwitcher />
            <VerifyBanner />
            <DemoBanner />
            {children}
          </View>
        );
      }}
      screenOptions={{
        headerTitle: "FreelanceGuard",
        headerTitleStyle: {
          fontFamily: "Manrope_700Bold",
          color: colors.foreground,
        },
        headerStyle: {
          backgroundColor: colors.primaryForeground,
        },
        headerShadowVisible: false,
      }}
    >
      <Stack.Screen
        name="login"
        options={{
          title: "Log in",
        }}
      />
      <Stack.Screen
        name="signup"
        options={{
          title: "Create account",
        }}
      />
      <Stack.Screen
        name="index"
        options={{
          title: "Deals",
        }}
      />
      <Stack.Screen
        name="deals/[id]"
        options={{
          title: "Deal",
        }}
      />
      <Stack.Screen
        name="deals/new"
        options={{
          title: "New deal",
        }}
      />
      <Stack.Screen
        name="rescue/[dealId]"
        options={{
          title: "Rescue",
        }}
      />
      <Stack.Screen
        name="invites"
        options={{
          title: "My invites",
        }}
      />
      <Stack.Screen
        name="activity"
        options={{
          title: "Activity",
        }}
      />
      <Stack.Screen
        name="summary"
        options={{
          title: "My summary",
        }}
      />
      <Stack.Screen
        name="profile"
        options={{
          title: "My profile",
        }}
      />
      <Stack.Screen
        name="inbox"
        options={{
          title: "Demo inbox",
        }}
      />
      <Stack.Screen
        name="verify-email"
        options={{
          title: "Verify email",
        }}
      />
      <Stack.Screen
        name="admin-usage"
        options={{
          title: "AI usage",
        }}
      />
    </Stack>
  );
}

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts({
    Manrope_400Regular,
    Manrope_500Medium,
    Manrope_600SemiBold,
    Manrope_700Bold,
  });

  // Wait for the font so text does not jump. If it fails, show the app in the system font.
  if (!fontsLoaded && !fontError) {
    return null;
  }

  return (
    <SessionProvider>
      <RootNavigator />
    </SessionProvider>
  );
}
