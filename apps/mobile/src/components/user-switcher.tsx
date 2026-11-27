import React from "react";
import { Pressable, Text, View } from "react-native";
import { useSession } from "../lib/session";
import { DEMO_USERS } from "../lib/demo-users";

export function UserSwitcher() {
  const { user, setUser, users, clearCustomUser } = useSession();

  return (
    <View className="flex-row items-center gap-1.5 flex-wrap">
      <Text className="text-xs text-slate-500 font-medium mr-1">Demo login</Text>
      {users.map((u) => {
        const isActive = u.id === user.id;
        const isCustom = !DEMO_USERS.some((seeded) => seeded.id === u.id);
        const label =
          u.name === "Admin" ? "Admin" : `${u.name} · ${u.roleLabel}`;
        return (
          <Pressable
            key={u.id}
            onPress={() => setUser(u)}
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
    </View>
  );
}
