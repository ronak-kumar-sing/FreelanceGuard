import { Platform } from "react-native";

export function apiUrl(): string {
  if (Platform.OS === "web" && typeof window !== "undefined") {
    return (
      process.env.EXPO_PUBLIC_WEB_API_URL ||
      `${window.location.protocol}//${window.location.hostname}:8000`
    );
  }
  return process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000";
}

export const API_URL = apiUrl();
