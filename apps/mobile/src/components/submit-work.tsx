import React, { useState } from "react";
import { Platform, Text, TextInput, View } from "react-native";
import { Button, ErrorBox } from "./ui";
import { api, ApiError } from "../lib/api";
import { SubmissionOut } from "../lib/types";
import { SAMPLE_DELIVERY_ATTACK, SAMPLE_DELIVERY_GOOD } from "../lib/sample-data";
import { useSession } from "../lib/session";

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
  const { user } = useSession();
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
        setError("Failed to submit work.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <View className="bg-slate-50 border border-slate-200 rounded-xl p-4 gap-3">
      <Text className="text-sm font-bold text-slate-900">Submit work</Text>

      {!isWeb && (
        <View className="bg-amber-50 border border-amber-200 rounded-lg p-2.5">
          <Text className="text-xs font-semibold text-amber-800">
            Submitting files works in the web demo
          </Text>
        </View>
      )}

      {/* Note to the client */}
      <View>
        <Text className="text-xs font-semibold text-slate-700 mb-1">
          Note to the client (optional)
        </Text>
        <TextInput
          value={note}
          onChangeText={setNote}
          placeholder="e.g. Here is the completed milestone delivery for your review"
          className="bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900"
        />
      </View>

      {/* File name */}
      <View>
        <Text className="text-xs font-semibold text-slate-700 mb-1">
          File name
        </Text>
        <TextInput
          value={fileName}
          onChangeText={setFileName}
          placeholder="delivery.md"
          className="bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm text-slate-900"
        />
      </View>

      {/* Delivered text */}
      <View>
        <Text className="text-xs font-semibold text-slate-700 mb-1">
          Delivered text
        </Text>
        <TextInput
          value={deliveredText}
          onChangeText={setDeliveredText}
          placeholder="Paste the text of your delivery. In this demo, files are text files."
          multiline
          numberOfLines={6}
          textAlignVertical="top"
          className="bg-white border border-slate-300 rounded-lg p-3 text-sm text-slate-900 min-h-[120px]"
        />
      </View>

      {/* Sample delivery buttons */}
      <View className="flex-row flex-wrap items-center gap-2">
        <Button
          variant="secondary"
          onPress={handleUseSampleGood}
          title="Use sample delivery"
          disabled={submitting}
        />
        <Button
          variant="secondary"
          onPress={handleUseSampleAttack}
          title="Use a tricky delivery"
          disabled={submitting}
        />
      </View>

      {error ? <ErrorBox message={error} /> : null}

      <View className="pt-1">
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
