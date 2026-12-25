import React from "react";
import { View, useWindowDimensions } from "react-native";
import { Icon } from "@/components/icon";
import { Text } from "@/components/reusables/text";
import { colors } from "@/lib/theme";

export function DemoBanner() {
  const { width } = useWindowDimensions();
  const isNarrow = width < 500;

  return (
    <View className="w-full min-h-6 bg-brass-soft py-1 px-4 flex-row items-center justify-center gap-1.5">
      <Icon name="shield" size={12} color={colors.brass} />
      <Text className="text-brass text-xs font-medium text-center shrink">
        {isNarrow
          ? "Demo · fake data only"
          : "Demo with fake data. Do not enter real names, contacts or files."}
      </Text>
    </View>
  );
}
