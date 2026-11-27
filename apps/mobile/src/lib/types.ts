export type DealStatus = "draft" | "locked" | "completed" | "cancelled";

export type MilestoneStatus =
  | "draft"
  | "funded"
  | "submitted"
  | "revision"
  | "paid"
  | "disputed"
  | "ghosted"
  | "refunded"
  | "transferred";

export type Currency = "INR" | "JPY";

export type Country = "IN" | "JP";

export type Action =
  | "fund"
  | "submit"
  | "request_revision"
  | "approve"
  | "auto_release"
  | "open_dispute"
  | "resolve_pay"
  | "resolve_refund"
  | "mark_ghosted"
  | "extend"
  | "cancel_refund"
  | "transfer_out"
  | "fund_by_transfer";

export interface VersionOut {
  number: number;
  content_hash: string;
  content: Record<string, unknown>;
  proposed_by_id: string;
  proposed_at: string;
  client_accepted_at: string | null;
  freelancer_accepted_at: string | null;
}

export interface MilestoneStateOut {
  id: string;
  position: number;
  title: string;
  price: number;
  due_date: string;
  status: MilestoneStatus;
  revisions_used: number;
  has_submission: boolean;
}

export interface DealDetailOut {
  id: string;
  title: string;
  country: Country;
  currency: Currency;
  status: DealStatus;
  client_id: string;
  freelancer_id: string;
  latest_version: VersionOut;
  locked_version_number: number | null;
  milestones: MilestoneStateOut[];
  total_price: number;
}

export interface BalancesOut {
  currency: Currency;
  client_wallet: number;
  freelancer_wallet: number;
  escrow: Record<string, number>;
}

export interface EventOut {
  seq: number;
  event_type: string;
  payload: Record<string, unknown>;
  actor_id: string | null;
  prev_hash: string;
  hash: string;
  created_at: string;
}
