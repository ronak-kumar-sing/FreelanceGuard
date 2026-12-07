import React from "react";
import { Text, View, useWindowDimensions } from "react-native";
import { Icon } from "./icon";

export function DemoBanner() {
  const { width } = useWindowDimensions();
  const isNarrow = width < 500;

  return (
    <View className="w-full bg-amber-500 py-1 px-4 flex-row items-center justify-center gap-1.5">
      <Icon name="shield" size={13} color="#451a03" />
      <Text className="text-amber-950 text-xs font-semibold text-center shrink">
        {isNarrow
          ? "Demo · fake data only"
          : "Demo with fake data. Do not enter real names, contacts or files."}
      </Text>
    </View>
  );
}
