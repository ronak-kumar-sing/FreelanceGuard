import "../tailwind.css";
import React from "react";
import { View } from "react-native";
import { Stack } from "expo-router";
import { SessionProvider } from "../lib/session";
import { UserSwitcher } from "../components/user-switcher";
import { DemoBanner } from "../components/demo-banner";

export default function RootLayout() {
  return (
    <SessionProvider>
      <Stack
        screenLayout={({ children }) => (
          <View style={{ flex: 1 }}>
            <DemoBanner />
            {children}
          </View>
        )}
        screenOptions={{
          headerTitle: "FreelanceGuard",
          headerTitleStyle: {
            fontWeight: "bold",
            color: "#0f172a",
          },
          headerStyle: {
            backgroundColor: "#ffffff",
          },
          headerShadowVisible: false,
          headerRight: () => <UserSwitcher />,
        }}
      >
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
      </Stack>
    </SessionProvider>
  );
}
