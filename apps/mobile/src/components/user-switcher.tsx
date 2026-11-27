import React from "react";
import { Pressable, Text, View } from "react-native";
import { useSession } from "../lib/session";

export function UserSwitcher() {
  const { user, setUser, users } = useSession();

  return (
    <View className="flex-row items-center gap-1.5 flex-wrap">
      <Text className="text-xs text-slate-500 font-medium mr-1">Demo login</Text>
      {users.map((u) => {
        const isActive = u.id === user.id;
        const label =
          u.name === "Admin" ? "Admin" : `${u.name} · ${u.roleLabel}`;
        return (
          <Pressable
            key={u.id}
            onPress={() => setUser(u)}
            className={`px-2.5 py-1 rounded-full border ${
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
    </View>
  );
}
