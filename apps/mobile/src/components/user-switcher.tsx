import React from "react";
import {
  Pressable,
  ScrollView,
  Text,
  View,
  useWindowDimensions,
} from "react-native";
import { useSession } from "../lib/session";
import { DEMO_USERS } from "../lib/demo-users";

export function UserSwitcher() {
  const { user, setUser, users, clearCustomUser } = useSession();
  const { width } = useWindowDimensions();
  const isNarrow = width < 500;

  return (
    <View className="w-full bg-white border-b border-slate-200 pl-4 py-2 flex-row items-center gap-2">
      <Text className="text-xs text-slate-500 font-medium shrink-0">
        Demo login
      </Text>
      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        className="flex-1"
        contentContainerClassName="flex-row items-center gap-1.5 pr-[72px]"
      >
        {users.map((u) => {
          const isActive = u.id === user.id;
          const isCustom = !DEMO_USERS.some((seeded) => seeded.id === u.id);
          const label = isNarrow
            ? u.name.replace(/^Candidate\b/, "Cand.")
            : u.name === "Admin"
              ? "Admin"
              : `${u.name} · ${u.roleLabel}`;

          return (
            <Pressable
              key={u.id}
              onPress={() => setUser(u)}
              accessibilityRole="button"
              accessibilityState={{ selected: isActive }}
              className={`px-2.5 py-1 rounded-full border flex-row items-center gap-1 ${
                isActive
                  ? isCustom
                    ? "bg-amber-600 border-amber-600"
                    : "bg-indigo-600 border-indigo-600"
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
              {isCustom && (
                <Pressable
                  hitSlop={8}
                  accessibilityRole="button"
                  accessibilityLabel={`Remove ${label}`}
                  onPress={() => {
                    if (clearCustomUser) {
                      clearCustomUser();
                    } else {
                      setUser(DEMO_USERS[0]);
                    }
                  }}
                  className="pl-0.5"
                >
                  <Text
                    className={`text-xs font-bold ${
                      isActive ? "text-white" : "text-slate-400"
                    }`}
                  >
                    ×
                  </Text>
                </Pressable>
              )}
            </Pressable>
          );
        })}
      </ScrollView>
    </View>
  );
}
