import React, { useState } from "react";
import { Platform, View } from "react-native";
import { Button, ErrorBox, Input, Label, Textarea } from "./ui";
import { Icon } from "./icon";
import { api, ApiError } from "../lib/api";
import { SubmissionOut } from "../lib/types";
import { SAMPLE_DELIVERY_ATTACK, SAMPLE_DELIVERY_GOOD } from "../lib/sample-data";
import { colors } from "@/lib/theme";
import { Text } from "@/components/reusables/text";

interface SubmitWorkProps {
  dealId: string;
  milestoneId: string;
  onSuccess: () => Promise<void> | void;
}

export function SubmitWork({
  dealId,
  milestoneId,
  onSuccess,
}: SubmitWorkProps) {
  const [note, setNote] = useState("");
  const [fileName, setFileName] = useState("delivery.md");
  const [deliveredText, setDeliveredText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isWeb = Platform.OS === "web";

  const handleUseSampleGood = () => {
    setFileName("delivery.md");
    setDeliveredText(SAMPLE_DELIVERY_GOOD);
    setError(null);
  };

  const handleUseSampleAttack = () => {
    setFileName("delivery.md");
    setDeliveredText(SAMPLE_DELIVERY_ATTACK);
    setError(null);
  };

  const handleSubmit = async () => {
    if (!isWeb) return;
    if (!deliveredText.trim()) {
      setError("Please provide the delivered text.");
      return;
    }

    setSubmitting(true);
    setError(null);

    try {
      const formData = new FormData();
      if (note.trim()) {
        formData.append("note", note.trim());
      }

      const cleanFileName = fileName.trim() || "delivery.md";
      const mimeType = cleanFileName.toLowerCase().endsWith(".md")
        ? "text/markdown"
        : "text/plain";

      const blob = new Blob([deliveredText], { type: mimeType });
      // Append file using web FormData signature
      (formData as unknown as { append: (name: string, value: unknown, filename?: string) => void }).append(
        "files",
        blob,
        cleanFileName
      );

      await api<SubmissionOut>(
        `/deals/${dealId}/milestones/${milestoneId}/submissions`,
        {
          method: "POST",
          form: formData,
        }
      );

      await onSuccess();
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError("Failed to submit work.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <View className="gap-3">
      <Text className="text-base font-semibold text-foreground">Submit work</Text>

      {!isWeb && (
        <View className="bg-warning-soft border border-warning/20 rounded-xl p-3 flex-row items-center gap-2.5">
          <Icon name="warning" size={16} color={colors.warning} />
          <Text className="text-xs font-semibold text-warning flex-1 min-w-0">
            Submitting files works in the web demo
          </Text>
        </View>
      )}

      {/* Note to the client */}
      <View className="gap-1.5">
        <Label>Note to the client (optional)</Label>
        <Input
          value={note}
          onChangeText={setNote}
          placeholder="e.g. Here is the completed milestone delivery for your review"
          accessibilityLabel="Note to the client (optional)"
          className="h-12 sm:h-12 rounded-xl bg-card shadow-none"
        />
      </View>

      {/* File name */}
      <View className="gap-1.5">
        <Label>File name</Label>
        <Input
          value={fileName}
          onChangeText={setFileName}
          placeholder="delivery.md"
          accessibilityLabel="File name"
          className="h-12 sm:h-12 rounded-xl bg-card shadow-none"
        />
      </View>

      {/* Delivered text */}
      <View className="gap-1.5">
        <Label>Delivered text</Label>
        <Textarea
          value={deliveredText}
          onChangeText={setDeliveredText}
          placeholder="Paste the text of your delivery. In this demo, files are text files."
          multiline
          numberOfLines={6}
          textAlignVertical="top"
          accessibilityLabel="Delivered text"
          className="min-h-[120px] rounded-xl bg-card shadow-none"
        />
      </View>

      {/* Sample delivery buttons */}
      <View className="flex-row flex-wrap items-center gap-2">
        <Button
          variant="secondary"
          size="sm"
          onPress={handleUseSampleGood}
          title="Use sample delivery"
          disabled={submitting}
        />
        <Button
          variant="secondary"
          size="sm"
          onPress={handleUseSampleAttack}
          title="Use a tricky delivery"
          disabled={submitting}
        />
      </View>

      {error ? <ErrorBox message={error} /> : null}

      <View className="pt-1 items-start">
        <Button
          variant="primary"
          onPress={handleSubmit}
          loading={submitting}
          disabled={submitting || !deliveredText.trim() || !isWeb}
          title="Submit work"
        />
      </View>
    </View>
  );
}
