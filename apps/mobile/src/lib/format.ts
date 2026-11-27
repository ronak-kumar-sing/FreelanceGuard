import { Currency } from "./types";

/**
 * Format money amounts according to currency rules:
 * - JPY amounts are whole yen -> ¥12,000
 * - INR amounts are paise -> ₹1,234.50
 */
export function formatMoney(
  amount: number,
  currency: Currency | string
): string {
  if (currency === "INR") {
    const rupees = amount / 100;
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(rupees);
  }

  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "JPY",
    maximumFractionDigits: 0,
  }).format(amount);
}

/**
 * Format ISO date string into readable format like "15 Dec 2026"
 */
export function formatDate(iso: string): string {
  if (!iso) return "";

  const parts = iso.split("T")[0].split("-");
  if (parts.length === 3) {
    const year = parseInt(parts[0], 10);
    const monthIndex = parseInt(parts[1], 10) - 1;
    const day = parseInt(parts[2], 10);
    const date = new Date(Date.UTC(year, monthIndex, day));
    return new Intl.DateTimeFormat("en-GB", {
      day: "numeric",
      month: "short",
      year: "numeric",
      timeZone: "UTC",
    }).format(date);
  }

  const date = new Date(iso);
  if (isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
}
