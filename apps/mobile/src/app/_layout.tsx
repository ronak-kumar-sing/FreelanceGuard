import "../tailwind.css";
import React from "react";
import { Stack } from "expo-router";
import { SessionProvider } from "../lib/session";
import { UserSwitcher } from "../components/user-switcher";

export default function RootLayout() {
  return (
    <SessionProvider>
      <Stack
        screenOptions={{
          headerTitle: "DealGuard",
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
