import {
  Currency,
  DealDetailOut,
  DealStatus,
  MilestoneStatus,
} from "./types";

export const DEAL_STATUSES: readonly DealStatus[] = [
  "draft",
  "locked",
  "completed",
  "cancelled",
];

export const MILESTONE_STATUSES: readonly MilestoneStatus[] = [
  "draft",
  "funded",
  "submitted",
  "revision",
  "paid",
  "disputed",
  "ghosted",
  "refunded",
  "transferred",
];

const ESCROW_STATUSES: ReadonlySet<MilestoneStatus> = new Set([
  "funded",
  "submitted",
  "revision",
  "disputed",
  "ghosted",
]);

const CURRENCY_ORDER: readonly Currency[] = ["INR", "JPY"];

export interface CurrencySummary {
  currency: Currency;
  dealCount: number;
  asClient: number;
  asFreelancer: number;
  dealsByStatus: Record<DealStatus, number>;
  milestonesByStatus: Partial<Record<MilestoneStatus, number>>;
  totalContractValue: number;
  paidValue: number;
  escrowValue: number;
  notFundedValue: number;
  refundedValue: number;
  openDisputes: number;
  ghostedMilestones: number;
}

function emptyCurrencySummary(currency: Currency): CurrencySummary {
  return {
    currency,
    dealCount: 0,
    asClient: 0,
    asFreelancer: 0,
    dealsByStatus: {
      draft: 0,
      locked: 0,
      completed: 0,
      cancelled: 0,
    },
    milestonesByStatus: {},
    totalContractValue: 0,
    paidValue: 0,
    escrowValue: 0,
    notFundedValue: 0,
    refundedValue: 0,
    openDisputes: 0,
    ghostedMilestones: 0,
  };
}

/**
 * Summarize a user's deals per currency. Amounts in different currencies
 * (such as INR and JPY) are kept strictly separate and never summed together.
 */
export function summarize(
  deals: DealDetailOut[],
  myId: string
): CurrencySummary[] {
  const byCurrency = new Map<Currency, CurrencySummary>();

  for (const deal of deals) {
    let entry = byCurrency.get(deal.currency);
    if (!entry) {
      entry = emptyCurrencySummary(deal.currency);
      byCurrency.set(deal.currency, entry);
    }

    entry.dealCount += 1;
    if (deal.client_id === myId) {
      entry.asClient += 1;
    }
    if (deal.freelancer_id === myId) {
      entry.asFreelancer += 1;
    }

    if (deal.status in entry.dealsByStatus) {
      entry.dealsByStatus[deal.status] += 1;
    }

    entry.totalContractValue += deal.total_price;

    if (deal.status === "draft" && deal.milestones.length === 0) {
      entry.notFundedValue += deal.total_price;
    }

    for (const milestone of deal.milestones) {
      entry.milestonesByStatus[milestone.status] =
        (entry.milestonesByStatus[milestone.status] ?? 0) + 1;

      if (milestone.status === "paid") {
        entry.paidValue += milestone.price;
      } else if (ESCROW_STATUSES.has(milestone.status)) {
        entry.escrowValue += milestone.price;
      } else if (milestone.status === "refunded") {
        entry.refundedValue += milestone.price;
      } else if (milestone.status === "draft" && deal.status !== "cancelled") {
        entry.notFundedValue += milestone.price;
      }

      if (milestone.status === "disputed") {
        entry.openDisputes += 1;
      } else if (milestone.status === "ghosted") {
        entry.ghostedMilestones += 1;
      }
    }
  }

  const ordered: CurrencySummary[] = [];
  for (const currency of CURRENCY_ORDER) {
    const entry = byCurrency.get(currency);
    if (entry) {
      ordered.push(entry);
      byCurrency.delete(currency);
    }
  }
  for (const remaining of byCurrency.values()) {
    ordered.push(remaining);
  }

  return ordered;
}
