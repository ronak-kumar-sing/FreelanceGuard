import React from "react";
import { Pressable, Text, View, useWindowDimensions } from "react-native";
import { useRouter } from "expo-router";
import { Icon } from "./icon";
import { formatDemoUserLabel } from "../lib/demo-users";
import { useSession } from "../lib/session";

export function UserSwitcher() {
  const { user, config, demoLogin, logout } = useSession();
  const router = useRouter();
  const { width } = useWindowDimensions();
  const isNarrow = width < 500;

  if (!user) {
    return null;
  }

  const demoUsers = config?.demo_users ?? [];
  const showDemoPills = Boolean(config?.demo_login) && demoUsers.length > 0;
  const isInvitedCandidate =
    user.roleLabel === "Invited freelancer" &&
    !demoUsers.some((seeded) => seeded.id === user.id);
  const initial = (user.name.trim()[0] ?? "?").toUpperCase();

  return (
    <View className="w-full bg-white border-b border-slate-200 py-1 gap-1">
      <View className="flex-row items-center justify-between gap-2 px-3 sm:px-4">
        <View className="flex-row items-center gap-1.5 flex-1 min-w-0">
          <View className="w-6 h-6 rounded-full bg-indigo-100 items-center justify-center shrink-0">
            <Text className="text-xs font-bold text-indigo-700">
              {initial}
            </Text>
          </View>
          <Text
            numberOfLines={1}
            className="text-xs text-slate-600 font-medium shrink"
          >
            Signed in as {user.name}
          </Text>
          <View className="px-2 py-0.5 rounded-full border border-slate-200 bg-slate-100 shrink-0">
            <Text className="text-[11px] font-medium text-slate-700">
              {user.roleLabel}
            </Text>
          </View>
        </View>
        <View className="flex-row items-center gap-1.5 shrink-0">
          {user.isAdmin ? (
            <Pressable
              onPress={() => {
                router.push("/admin-usage");
              }}
              hitSlop={6}
              accessibilityRole="button"
              className="px-2 py-0.5 rounded-full border border-indigo-200 bg-indigo-50 active:bg-indigo-100 shrink-0"
            >
              <Text className="text-xs font-semibold text-indigo-700">
                AI usage
              </Text>
            </Pressable>
          ) : null}
          <Pressable
            onPress={() => {
              void logout();
            }}
            hitSlop={6}
            accessibilityRole="button"
            accessibilityLabel="Log out"
            className="px-2 py-0.5 rounded-lg border border-slate-300 bg-white active:bg-slate-100 flex-row items-center gap-1 shrink-0"
          >
            <Icon name="logout" size={13} color="#334155" />
            <Text className="text-xs font-semibold text-slate-700">
              Log out
            </Text>
          </Pressable>
        </View>
      </View>

      {showDemoPills ? (
        <View className="flex-row flex-wrap items-center gap-1.5 px-3 sm:px-4">
          <Text className="text-xs text-slate-500 font-medium shrink-0">
            Demo login
          </Text>
          {demoUsers.map((demoUser) => {
            const isActive = demoUser.id === user.id;
            const label = formatDemoUserLabel(
              demoUser.display_name,
              demoUser.role_label,
              isNarrow
            );

            return (
              <Pressable
                key={demoUser.id}
                onPress={() => {
                  void demoLogin(
                    demoUser.id,
                    demoUser.display_name,
                    demoUser.role_label
                  );
                }}
                hitSlop={4}
                accessibilityRole="button"
                accessibilityState={{ selected: isActive }}
                className={`px-2 py-0.5 rounded-full border flex-row items-center gap-1 ${
                  isActive
                    ? "bg-indigo-600 border-indigo-600"
                    : "bg-white border-slate-200 active:bg-slate-100"
                }`}
              >
                <Text
                  className={`text-xs font-medium ${
                    isActive ? "text-white" : "text-slate-700"
                  }`}
                >
                  {label}
                </Text>
              </Pressable>
            );
          })}

          {isInvitedCandidate ? (
            <View className="px-2 py-0.5 rounded-full border bg-amber-600 border-amber-600 flex-row items-center gap-1">
              <Text className="text-xs font-medium text-white">
                {formatDemoUserLabel(user.name, user.roleLabel, isNarrow)}
              </Text>
              <Pressable
                hitSlop={8}
                accessibilityRole="button"
                accessibilityLabel={`Remove ${user.name}`}
                onPress={() => {
                  const fallback = demoUsers[0];
                  if (fallback) {
                    void demoLogin(
                      fallback.id,
                      fallback.display_name,
                      fallback.role_label
                    );
                  }
                }}
                className="pl-0.5"
              >
                <Icon name="close" size={12} color="#ffffff" />
              </Pressable>
            </View>
          ) : null}
        </View>
      ) : null}
    </View>
  );
}
