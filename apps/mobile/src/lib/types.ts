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

export interface ChatDraftMilestoneOut {
  title: string;
  done_when: string[];
  price: number | null;
  due_date: string | null;
  evidence?: string[];
}

export interface ChatDraftOut {
  title: string;
  country: Country | null;
  currency: Currency | null;
  milestones: ChatDraftMilestoneOut[];
  missing_info: string[];
  model: string;
  ai_run_id: string;
}

export interface ChatToDealIn {
  chat_text: string;
}

export interface ClarityGoalIn {
  title: string;
  done_when: string[];
}

export interface ClarityCheckIn {
  goals: ClarityGoalIn[];
}

export interface ClarityOut {
  title: string;
  score: number;
  passed: boolean;
  problems: string[];
  suggested_done_when: string[];
  goal_hash: string;
}

export interface MilestoneIn {
  title: string;
  done_when: string[];
  price: number;
  due_date: string;
}

export interface CreateDealIn {
  title: string;
  country: Country;
  currency: Currency;
  milestones: MilestoneIn[];
  freelancer_id: string;
}

export interface AcceptIn {
  content_hash: string;
}

export interface TopUpIn {
  amount: number;
}

export interface ActionIn {
  action: Action;
}

export interface SubmissionFileOut {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  text_status: string;
  page_count?: number | null;
  text_chars?: number;
}

export interface SubmissionOut {
  id: string;
  milestone_id: string;
  round: number;
  note?: string | null;
  links: string[];
  created_at: string;
  files: SubmissionFileOut[];
}

export type AiDocumentKind =
  | "evidence_pack"
  | "breach_notice"
  | "rulebook_check"
  | "submission_check"
  | "handover_pack";

export type AiDocumentStatus = "draft" | "sent";

export interface AiDocumentOut {
  id: string;
  kind: AiDocumentKind;
  status: AiDocumentStatus;
  milestone_id: string | null;
  content: Record<string, unknown>;
  chain_head_hash: string;
  created_by_id: string | null;
  created_at: string;
  sent_at: string | null;
}

export interface SubmissionCheckIn {
  submission_id?: string | null;
}

export interface SubmissionCheckEvidence {
  source?: string;
  filename?: string | null;
  quote: string;
}

export type SubmissionVerdict = "met" | "not_met" | "cannot_check" | null;

export interface SubmissionCheckItem {
  item: number;
  done_when: string;
  verdict: SubmissionVerdict;
  reason: string;
  evidence: SubmissionCheckEvidence[];
  needs_review: boolean;
}

export interface SubmissionCheckSummary {
  met: number;
  not_met: number;
  cannot_check: number;
  no_verdict: number;
  needs_review?: number;
}

export interface SubmissionCheckSource {
  id?: string;
  filename: string;
  text_status?: string;
  words?: number;
  removed: boolean;
}

export interface SubmissionCheckInjectionFlag {
  source?: string;
  line_no?: number;
  preview?: string;
}

export interface SubmissionCheckInjectionWarning {
  flags?: SubmissionCheckInjectionFlag[];
  model_reported?: boolean;
  text?: string;
}

export interface SubmissionCheckContent {
  submission_id?: string;
  round?: number;
  ai_verdicts_available: boolean;
  summary?: SubmissionCheckSummary;
  items: SubmissionCheckItem[];
  sources?: SubmissionCheckSource[];
  source_fixes?: unknown[];
  links_not_checked?: number;
  injection_warning?: SubmissionCheckInjectionWarning | string | null;
  review_banner?: string | null;
  disclaimer?: string;
  text_cut_for_check?: boolean;
}

export function parseSubmissionCheckContent(
  raw: unknown
): SubmissionCheckContent | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;

  const ai_verdicts_available =
    typeof obj.ai_verdicts_available === "boolean"
      ? obj.ai_verdicts_available
      : true;

  const items: SubmissionCheckItem[] = [];
  if (Array.isArray(obj.items)) {
    for (const rawItem of obj.items) {
      if (rawItem && typeof rawItem === "object") {
        const it = rawItem as Record<string, unknown>;
        const itemNum = typeof it.item === "number" ? it.item : 0;
        const done_when = typeof it.done_when === "string" ? it.done_when : "";
        let verdict: SubmissionVerdict = null;
        if (
          it.verdict === "met" ||
          it.verdict === "not_met" ||
          it.verdict === "cannot_check"
        ) {
          verdict = it.verdict;
        }
        const reason = typeof it.reason === "string" ? it.reason : "";
        const needs_review =
          typeof it.needs_review === "boolean" ? it.needs_review : false;

        const evidence: SubmissionCheckEvidence[] = [];
        if (Array.isArray(it.evidence)) {
          for (const rawEv of it.evidence) {
            if (rawEv && typeof rawEv === "object") {
              const ev = rawEv as Record<string, unknown>;
              const quote = typeof ev.quote === "string" ? ev.quote : "";
              const filename =
                typeof ev.filename === "string" ? ev.filename : null;
              const source =
                typeof ev.source === "string" ? ev.source : undefined;
              evidence.push({ quote, filename, source });
            }
          }
        }

        items.push({
          item: itemNum,
          done_when,
          verdict,
          reason,
          evidence,
          needs_review,
        });
      }
    }
  }

  const sources: SubmissionCheckSource[] = [];
  if (Array.isArray(obj.sources)) {
    for (const rawSrc of obj.sources) {
      if (rawSrc && typeof rawSrc === "object") {
        const src = rawSrc as Record<string, unknown>;
        const filename = typeof src.filename === "string" ? src.filename : "";
        const removed = typeof src.removed === "boolean" ? src.removed : false;
        sources.push({ filename, removed });
      }
    }
  }

  let injection_warning: SubmissionCheckInjectionWarning | string | null = null;
  if (typeof obj.injection_warning === "string") {
    injection_warning = obj.injection_warning;
  } else if (
    obj.injection_warning &&
    typeof obj.injection_warning === "object"
  ) {
    const iw = obj.injection_warning as Record<string, unknown>;
    const flags: SubmissionCheckInjectionFlag[] = [];
    if (Array.isArray(iw.flags)) {
      for (const rawFlag of iw.flags) {
        if (rawFlag && typeof rawFlag === "object") {
          const fl = rawFlag as Record<string, unknown>;
          flags.push({
            source: typeof fl.source === "string" ? fl.source : undefined,
            line_no: typeof fl.line_no === "number" ? fl.line_no : undefined,
            preview: typeof fl.preview === "string" ? fl.preview : undefined,
          });
        }
      }
    }
    injection_warning = {
      flags,
      model_reported:
        typeof iw.model_reported === "boolean" ? iw.model_reported : undefined,
      text: typeof iw.text === "string" ? iw.text : undefined,
    };
  }

  let summary: SubmissionCheckSummary | undefined = undefined;
  if (obj.summary && typeof obj.summary === "object") {
    const s = obj.summary as Record<string, unknown>;
    summary = {
      met: typeof s.met === "number" ? s.met : 0,
      not_met: typeof s.not_met === "number" ? s.not_met : 0,
      cannot_check: typeof s.cannot_check === "number" ? s.cannot_check : 0,
      no_verdict: typeof s.no_verdict === "number" ? s.no_verdict : 0,
      needs_review:
        typeof s.needs_review === "number" ? s.needs_review : undefined,
    };
  }

  const review_banner =
    typeof obj.review_banner === "string" ? obj.review_banner : null;
  const disclaimer =
    typeof obj.disclaimer === "string" ? obj.disclaimer : undefined;

  return {
    submission_id:
      typeof obj.submission_id === "string" ? obj.submission_id : undefined,
    round: typeof obj.round === "number" ? obj.round : undefined,
    ai_verdicts_available,
    summary,
    items,
    sources,
    injection_warning,
    review_banner,
    disclaimer,
  };
}
