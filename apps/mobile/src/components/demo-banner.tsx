import React from "react";
import { Text, View, useWindowDimensions } from "react-native";

export function DemoBanner() {
  const { width } = useWindowDimensions();
  const isNarrow = width < 500;

  return (
    <View className="w-full bg-amber-500 py-1.5 px-4 items-center justify-center">
      <Text className="text-amber-950 text-xs font-semibold text-center">
        {isNarrow
          ? "Demo · fake data only"
          : "Demo with fake data. Do not enter real names, contacts or files."}
      </Text>
    </View>
  );
}
