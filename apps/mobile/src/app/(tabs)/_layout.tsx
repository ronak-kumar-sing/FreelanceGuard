import React from "react";
import {
  StyleSheet,
  View,
  useWindowDimensions,
  type ColorValue,
} from "react-native";
import { Tabs } from "expo-router/js-tabs";
import { Icon, type IconName } from "@/components/icon";
import { Text } from "@/components/reusables/text";
import { AccountButton } from "@/components/user-switcher";
import { DemoBanner } from "@/components/demo-banner";
import { VerifyBanner } from "@/components/verify-banner";
import { colors } from "@/lib/theme";

function tabIcon(name: IconName) {
  return ({ color }: { color: ColorValue }) => (
    <Icon
      name={name}
      size={22}
      color={typeof color === "string" ? color : colors.mutedForeground}
    />
  );
}

export default function TabsLayout() {
  const { width } = useWindowDimensions();
  const isSideBar = width >= 900;

  return (
    <Tabs
      screenLayout={({ children }) => (
        <View style={{ flex: 1 }}>
          <VerifyBanner />
          <DemoBanner />
          {children}
        </View>
      )}
      screenOptions={{
        tabBarPosition: isSideBar ? "left" : "bottom",
        tabBarActiveTintColor: colors.primary,
        tabBarInactiveTintColor: colors.mutedForeground,
        tabBarLabelStyle: {
          fontFamily: "Manrope_600SemiBold",
          fontSize: 11,
        },
        tabBarStyle: {
          backgroundColor: colors.card,
          borderTopColor: colors.border,
          borderTopWidth: StyleSheet.hairlineWidth,
          elevation: 0,
          shadowOpacity: 0,
          ...(isSideBar
            ? {
                borderRightColor: colors.border,
                borderRightWidth: StyleSheet.hairlineWidth,
              }
            : {}),
        },
        headerStyle: {
          backgroundColor: colors.background,
        },
        headerShadowVisible: false,
        headerTitleStyle: {
          fontFamily: "Manrope_700Bold",
          fontSize: 17,
          color: colors.foreground,
        },
        headerTintColor: colors.primary,
        headerTitleAlign: "left",
        headerTitle: () => (
          <View className="flex-row items-center gap-2">
            <Icon name="shield" size={20} color={colors.primary} />
            <Text className="text-[17px] font-bold text-foreground">
              FreelanceGuard
            </Text>
          </View>
        ),
        headerRight: () => (
          <View className="mr-3">
            <AccountButton />
          </View>
        ),
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: "Deals",
          tabBarIcon: tabIcon("work"),
        }}
      />
      <Tabs.Screen
        name="activity"
        options={{
          title: "Activity",
          tabBarIcon: tabIcon("activity"),
        }}
      />
      <Tabs.Screen
        name="invites"
        options={{
          title: "Invites",
          tabBarIcon: tabIcon("invites"),
        }}
      />
      <Tabs.Screen
        name="summary"
        options={{
          title: "Summary",
          tabBarIcon: tabIcon("summary"),
        }}
      />
      <Tabs.Screen
        name="profile"
        options={{
          title: "Profile",
          tabBarIcon: tabIcon("profile"),
        }}
      />
    </Tabs>
  );
}
