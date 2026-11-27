import React from "react";
import { Text, View } from "react-native";
import { Card, H1, Screen } from "../../components/ui";

export default function NewDealScreen() {
  return (
    <Screen>
      <View className="mb-6">
        <H1>New deal</H1>
      </View>
      <Card>
        <Text className="text-base text-slate-800 font-semibold">
          Create a deal from a chat: coming in the next slice.
        </Text>
      </Card>
    </Screen>
  );
}
