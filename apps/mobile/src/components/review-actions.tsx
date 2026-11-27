import React, { useState } from "react";
import { Text, View } from "react-native";
import { Button, ErrorBox } from "./ui";
import { api, ApiError } from "../lib/api";
import { Action, DealDetailOut } from "../lib/types";
import { useSession } from "../lib/session";

interface ReviewActionsProps {
  dealId: string;
  milestoneId: string;
  freelancerName?: string;
  onSuccess: () => Promise<void> | void;
}

export function ReviewActions({
  dealId,
  milestoneId,
  freelancerName = "Kenji",
  onSuccess,
}: ReviewActionsProps) {
  const { user } = useSession();
  const [acting, setActing] = useState<Action | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleAction = async (action: "approve" | "request_revision") => {
    if (acting) return;
    setActing(action);
    setError(null);

    try {
      await api<DealDetailOut>(
        `/deals/${dealId}/milestones/${milestoneId}/actions`,
        {
          method: "POST",
          json: { action },
          userId: user.id,
        }
      );
      await onSuccess();
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError(
          `Failed to ${action === "approve" ? "approve" : "request revision"}.`
        );
      }
    } finally {
      setActing(null);
    }
  };

  return (
    <View className="gap-2">
      <View className="flex-row flex-wrap items-center gap-3">
        <Button
          variant="primary"
          onPress={() => handleAction("approve")}
          loading={acting === "approve"}
          disabled={acting !== null}
          title="Approve and pay"
        />
        <Button
          variant="secondary"
          onPress={() => handleAction("request_revision")}
          loading={acting === "request_revision"}
          disabled={acting !== null}
          title="Ask for a revision"
        />
      </View>
      <Text className="text-xs text-slate-500">
        Approving releases the escrow for this milestone to {freelancerName}{" "}
        (simulated).
      </Text>
      {error ? <ErrorBox message={error} className="mt-2" /> : null}
    </View>
  );
}
