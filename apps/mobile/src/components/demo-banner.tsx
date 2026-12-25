import React from "react";
import { View, useWindowDimensions } from "react-native";
import { Icon } from "./icon";
import { colors } from "@/lib/theme";
import { Text } from "@/components/reusables/text";

export function DemoBanner() {
  const { width } = useWindowDimensions();
  const isNarrow = width < 500;

  return (
    <View className="w-full bg-warning py-1 px-4 flex-row items-center justify-center gap-1.5">
      <Icon name="shield" size={13} color={colors.brass} />
      <Text className="text-warning text-xs font-semibold text-center shrink">
        {isNarrow
          ? "Demo · fake data only"
          : "Demo with fake data. Do not enter real names, contacts or files."}
      </Text>
    </View>
  );
}
