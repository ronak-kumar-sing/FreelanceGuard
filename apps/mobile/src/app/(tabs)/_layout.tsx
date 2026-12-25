import React from "react";
import {
  StyleSheet,
  View,
  useWindowDimensions,
  type ColorValue,
} from "react-native";
import { Tabs } from "expo-router/js-tabs";
import { useSafeAreaInsets } from "react-native-safe-area-context";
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
  const insets = useSafeAreaInsets();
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
        ...(isSideBar
          ? {
              tabBarActiveBackgroundColor: colors.accent,
              tabBarInactiveBackgroundColor: "transparent",
            }
          : {}),
        tabBarLabelStyle: {
          fontFamily: "Manrope_600SemiBold",
          fontSize: isSideBar ? 14 : 11,
          lineHeight: isSideBar ? 20 : 14,
        },
        tabBarStyle: {
          backgroundColor: colors.card,
          elevation: 0,
          shadowOpacity: 0,
          ...(isSideBar
            ? {
                width: 220,
                minWidth: 220,
                paddingTop: 12,
                borderTopWidth: 0,
                borderRightColor: colors.border,
                borderRightWidth: StyleSheet.hairlineWidth,
              }
            : {
                // Icon 28 + label 14 + library padding 10 + bar padding 12, plus the border.
                height: 66 + insets.bottom,
                paddingTop: 6,
                paddingBottom: insets.bottom + 6,
                borderTopColor: colors.border,
                borderTopWidth: StyleSheet.hairlineWidth,
              }),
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
          <View className="mr-4">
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
