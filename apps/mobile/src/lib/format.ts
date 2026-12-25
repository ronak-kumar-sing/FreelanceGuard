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

/**
 * Format ISO date-time string into local time like "26 Dec 2026, 01:45".
 */
export function formatDateTime(iso: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

/**
 * Convert user-entered price/amount string to minor units.
 * - JPY: whole yen ("12000" -> 12000)
 * - INR: rupees with up to 2 decimals -> paise ("1234.5" -> 123450)
 * Empty, negative, or not a number -> null
 */
export function toMinorUnits(
  text: string,
  currency: Currency | string
): number | null {
  if (!text) return null;
  const trimmed = text.trim();
  if (!trimmed) return null;

  if (currency === "INR") {
    // Rupees with up to 2 decimals -> paise
    const match = trimmed.match(/^(\d+)(?:\.(\d{1,2}))?$/);
    if (!match) return null;
    const rupees = parseInt(match[1], 10);
    const paiseStr = (match[2] ?? "").padEnd(2, "0");
    const paise = parseInt(paiseStr || "0", 10);
    const totalPaise = rupees * 100 + paise;
    if (isNaN(totalPaise) || totalPaise < 0) return null;
    return totalPaise;
  }

  // JPY: whole yen
  if (!/^\d+$/.test(trimmed)) {
    return null;
  }
  const yen = parseInt(trimmed, 10);
  if (isNaN(yen) || yen < 0) return null;
  return yen;
}

/**
 * Convert minor units back to user-editable string for prefilling inputs.
 * - JPY: whole yen
 * - INR: rupees with up to 2 decimals (e.g. 123450 -> "1234.5", 123400 -> "1234")
 */
export function fromMinorUnits(
  amount: number | null | undefined,
  currency: Currency | string
): string {
  if (amount == null || isNaN(amount)) return "";

  if (currency === "INR") {
    const rupees = amount / 100;
    const fixed = rupees.toFixed(2);
    return String(Number(fixed));
  }

  return Math.round(amount).toString();
}
