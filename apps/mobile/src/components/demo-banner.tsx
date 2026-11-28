import React from "react";
import { Text, View } from "react-native";

export function DemoBanner() {
  return (
    <View className="w-full bg-amber-500 py-1.5 px-4 items-center justify-center">
      <Text className="text-amber-950 text-xs font-semibold text-center">
        Demo with fake data. Do not enter real names, contacts or files.
      </Text>
    </View>
  );
}
