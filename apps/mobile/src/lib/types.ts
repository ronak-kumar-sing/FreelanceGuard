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
  // Each side sees only its own wallet; the other one is null.
  client_wallet: number | null;
  freelancer_wallet: number | null;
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

export type RescueStatus = "draft" | "matched" | "confirmed" | "closed";

export type InviteStatus =
  | "invited"
  | "accepted"
  | "declined"
  | "expired"
  | "withdrawn";

export interface RescueRoleMilestone {
  position: number;
  title: string;
  done_when: string[];
  movable: boolean;
  blocked_reason?: string;
}

export interface RescueRole {
  milestones: RescueRoleMilestone[];
  budget_left: number;
  currency: Currency | string;
  deadline: string;
  skills: string[];
  skills_source: string;
  movable_count?: number;
  note?: string;
}

export interface CandidateTrust {
  completed_milestones?: number;
  on_time_percent?: number | null;
  deals_abandoned?: number;
  status?: string;
}

export interface CandidateParts {
  similarity?: number;
  overlap?: number;
  trust?: number;
}

export interface RescueCandidate {
  rank: number;
  user_id: string;
  headline: string;
  skills: string[];
  languages: string[];
  rate_min: number;
  rate_max: number;
  available_from?: string;
  hours_per_week: number;
  trust?: CandidateTrust;
  score: number;
  parts?: CandidateParts;
  why: string;
  why_source?: string;
}

export interface RescueInviteOut {
  id: string;
  rescue_id: string;
  deal_id: string;
  rank: number;
  status: InviteStatus;
  headline: string;
  skills: string[];
  display_name?: string | null;
  answered_at?: string | null;
  expires_at: string;
  created_at: string;
}

export interface RescueRequestOut {
  id: string;
  deal_id: string;
  created_by_id: string;
  status: RescueStatus;
  role: Record<string, unknown>;
  candidates?: unknown;
  ai_run_id?: string | null;
  new_deal_id?: string | null;
  created_at: string;
  updated_at: string;
}

export function parseRescueRole(raw: unknown): RescueRole | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;

  const milestones: RescueRoleMilestone[] = [];
  if (Array.isArray(obj.milestones)) {
    for (const item of obj.milestones) {
      if (item && typeof item === "object") {
        const m = item as Record<string, unknown>;
        const position = typeof m.position === "number" ? m.position : 0;
        const title = typeof m.title === "string" ? m.title : "";
        const done_when: string[] = [];
        if (Array.isArray(m.done_when)) {
          for (const dw of m.done_when) {
            if (typeof dw === "string") {
              done_when.push(dw);
            }
          }
        }
        const movable = typeof m.movable === "boolean" ? m.movable : false;
        const blocked_reason =
          typeof m.blocked_reason === "string" ? m.blocked_reason : undefined;
        milestones.push({
          position,
          title,
          done_when,
          movable,
          blocked_reason,
        });
      }
    }
  }

  const budget_left = typeof obj.budget_left === "number" ? obj.budget_left : 0;
  const currency = typeof obj.currency === "string" ? obj.currency : "JPY";
  const deadline = typeof obj.deadline === "string" ? obj.deadline : "";
  const skills: string[] = [];
  if (Array.isArray(obj.skills)) {
    for (const s of obj.skills) {
      if (typeof s === "string") {
        skills.push(s);
      }
    }
  }
  const skills_source =
    typeof obj.skills_source === "string" ? obj.skills_source : "none";
  const movable_count =
    typeof obj.movable_count === "number" ? obj.movable_count : undefined;
  const note = typeof obj.note === "string" ? obj.note : undefined;

  return {
    milestones,
    budget_left,
    currency,
    deadline,
    skills,
    skills_source,
    movable_count,
    note,
  };
}

export function parseRescueCandidates(raw: unknown): RescueCandidate[] {
  if (!Array.isArray(raw)) return [];
  const candidates: RescueCandidate[] = [];

  for (const item of raw) {
    if (item && typeof item === "object") {
      const c = item as Record<string, unknown>;
      const rank = typeof c.rank === "number" ? c.rank : 0;
      const user_id = typeof c.user_id === "string" ? c.user_id : "";
      const headline = typeof c.headline === "string" ? c.headline : "";
      const skills: string[] = [];
      if (Array.isArray(c.skills)) {
        for (const s of c.skills) {
          if (typeof s === "string") skills.push(s);
        }
      }
      const languages: string[] = [];
      if (Array.isArray(c.languages)) {
        for (const l of c.languages) {
          if (typeof l === "string") languages.push(l);
        }
      }
      const rate_min = typeof c.rate_min === "number" ? c.rate_min : 0;
      const rate_max = typeof c.rate_max === "number" ? c.rate_max : 0;
      const available_from =
        typeof c.available_from === "string" ? c.available_from : undefined;
      const hours_per_week =
        typeof c.hours_per_week === "number" ? c.hours_per_week : 0;
      const score = typeof c.score === "number" ? c.score : 0;
      const why = typeof c.why === "string" ? c.why : "";
      const why_source =
        typeof c.why_source === "string" ? c.why_source : undefined;

      let trust: CandidateTrust | undefined = undefined;
      if (c.trust && typeof c.trust === "object") {
        const t = c.trust as Record<string, unknown>;
        trust = {
          completed_milestones:
            typeof t.completed_milestones === "number"
              ? t.completed_milestones
              : undefined,
          on_time_percent:
            typeof t.on_time_percent === "number"
              ? t.on_time_percent
              : null,
          deals_abandoned:
            typeof t.deals_abandoned === "number"
              ? t.deals_abandoned
              : undefined,
          status: typeof t.status === "string" ? t.status : undefined,
        };
      }

      candidates.push({
        rank,
        user_id,
        headline,
        skills,
        languages,
        rate_min,
        rate_max,
        available_from,
        hours_per_week,
        trust,
        score,
        why,
        why_source,
      });
    }
  }

  return candidates;
}

export interface PrivateBriefMilestone {
  position: number;
  title: string;
  done_when: string[];
  status: string;
}

export interface PrivateBriefDelivered {
  paid_milestones: number;
  files_after_confirm: number;
}

export interface PrivateBrief {
  skills: string[];
  milestones: PrivateBriefMilestone[];
  budget_left: number;
  currency: string;
  deadline: string;
  delivered: PrivateBriefDelivered;
  summary: string[];
  note: string;
  redaction: "ai" | "code_only";
  hidden_lines: number;
}

export interface RevealedDetails {
  deal_title: string;
  client_display_name: string;
}

export interface MyRescueInviteOut {
  id: string;
  rescue_id: string;
  deal_id: string;
  rank: number;
  status: InviteStatus;
  brief: unknown;
  expires_at: string;
  answered_at?: string | null;
  created_at: string;
  revealed?: unknown;
}

export interface SharedHandoverOut {
  agreed: unknown[];
  files_shared: unknown[];
  links_shared: string[];
  summary: unknown[];
}

export interface RescueConfirmIn {
  invite_id: string;
}

export function parsePrivateBrief(raw: unknown): PrivateBrief | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;

  const skills: string[] = [];
  if (Array.isArray(obj.skills)) {
    for (const s of obj.skills) {
      if (typeof s === "string") skills.push(s);
    }
  }

  const milestones: PrivateBriefMilestone[] = [];
  if (Array.isArray(obj.milestones)) {
    for (const item of obj.milestones) {
      if (item && typeof item === "object") {
        const m = item as Record<string, unknown>;
        const position = typeof m.position === "number" ? m.position : 0;
        const title = typeof m.title === "string" ? m.title : "";
        const status = typeof m.status === "string" ? m.status : "not started";
        const done_when: string[] = [];
        if (Array.isArray(m.done_when)) {
          for (const dw of m.done_when) {
            if (typeof dw === "string") done_when.push(dw);
          }
        }
        milestones.push({ position, title, done_when, status });
      }
    }
  }

  const budget_left = typeof obj.budget_left === "number" ? obj.budget_left : 0;
  const currency = typeof obj.currency === "string" ? obj.currency : "JPY";
  const deadline = typeof obj.deadline === "string" ? obj.deadline : "";

  let paid_milestones = 0;
  let files_after_confirm = 0;
  if (obj.delivered && typeof obj.delivered === "object") {
    const d = obj.delivered as Record<string, unknown>;
    paid_milestones =
      typeof d.paid_milestones === "number" ? d.paid_milestones : 0;
    files_after_confirm =
      typeof d.files_after_confirm === "number" ? d.files_after_confirm : 0;
  }

  const summary: string[] = [];
  if (Array.isArray(obj.summary)) {
    for (const s of obj.summary) {
      if (typeof s === "string") summary.push(s);
    }
  }

  const note = typeof obj.note === "string" ? obj.note : "";
  const redaction: "ai" | "code_only" =
    obj.redaction === "ai" ? "ai" : "code_only";
  const hidden_lines =
    typeof obj.hidden_lines === "number" ? obj.hidden_lines : 0;

  return {
    skills,
    milestones,
    budget_left,
    currency,
    deadline,
    delivered: { paid_milestones, files_after_confirm },
    summary,
    note,
    redaction,
    hidden_lines,
  };
}

export function parseRevealed(raw: unknown): RevealedDetails | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  const deal_title = typeof obj.deal_title === "string" ? obj.deal_title : "";
  const client_display_name =
    typeof obj.client_display_name === "string" ? obj.client_display_name : "";
  if (!deal_title && !client_display_name) return null;
  return { deal_title, client_display_name };
}

export type DraftKind = "reminder" | "change_request" | "handover_pack";

export type DraftStatus = "pending" | "approved" | "rejected";

export type DraftSource = "agent" | "mcp";

export interface AgentDraftOut {
  id: string;
  kind: DraftKind;
  status: DraftStatus;
  milestone_id: string | null;
  for_user_id: string;
  source: DraftSource;
  content: Record<string, unknown>;
  result_ref: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface DraftApproveIn {
  edited_text?: string | null;
}

export interface DraftRejectIn {
  note?: string | null;
}

export interface UserOut {
  id: string;
  email: string;
  display_name: string;
  email_verified: boolean;
  is_admin: boolean;
}

export interface OutboxEmailOut {
  id: string;
  subject: string;
  body: string;
  created_at: string;
}

export interface VerifyEmailIn {
  token: string;
}

export interface LoginOut {
  access_token: string;
  token_type: "bearer";
  user: UserOut;
}

export interface DemoUserOut {
  id: string;
  display_name: string;
  role_label: string;
}

export interface AuthConfigOut {
  auth_mode: "jwt" | "fake";
  demo_login: boolean;
  demo_users: DemoUserOut[];
}

export interface LoginIn {
  email: string;
  password: string;
}

export interface SignupIn {
  email: string;
  display_name: string;
  password: string;
}

export interface DemoLoginIn {
  user_id: string;
}

export type ChangeLabel = "revision" | "new_work";

export type ChangeRequestStatus =
  | "pending"
  | "accepted_revision"
  | "accepted_new_work"
  | "rejected";

export type ChangeRequestDecision =
  | "accepted_revision"
  | "accepted_new_work"
  | "rejected";

export interface ChangeRequestIn {
  milestone_id: string;
  text: string;
}

export interface DecisionIn {
  decision: ChangeRequestDecision;
}

export interface ChangeRequestOut {
  id: string;
  milestone_id: string;
  requested_by_id: string;
  text: string;
  status: ChangeRequestStatus;
  ai_label: ChangeLabel | null;
  ai_reason: string | null;
  ai_confidence: number | null;
  decided_by_id: string | null;
  decided_at: string | null;
  created_at: string;
  ai_error?: string | null;
}

export interface RulebookSummary {
  pass: number;
  missing: number;
  warning: number;
}

export interface RulebookCitation {
  ref: string;
  citation_id: string;
  document_title: string;
  heading: string | null;
  source_note: string | null;
  binding_ja: string | null;
}

export interface RulebookCheckItem {
  id: string;
  title: string;
  status: string;
  detail: string;
  explanation: string | null;
  refs: string[];
  citations: RulebookCitation[];
  binding_ja?: string | null;
}

export interface RulebookCheckContent {
  country: string;
  version_number?: number;
  summary: RulebookSummary;
  explanations_available?: boolean;
  checks: RulebookCheckItem[];
  binding_ja?: string | null;
  disclaimer: string;
}

export function parseRulebookCheckContent(
  raw: unknown
): RulebookCheckContent | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;

  const country = typeof obj.country === "string" ? obj.country : "";
  const version_number =
    typeof obj.version_number === "number" ? obj.version_number : undefined;
  const explanations_available =
    typeof obj.explanations_available === "boolean"
      ? obj.explanations_available
      : undefined;

  let summary: RulebookSummary = { pass: 0, missing: 0, warning: 0 };
  if (obj.summary && typeof obj.summary === "object") {
    const s = obj.summary as Record<string, unknown>;
    summary = {
      pass: typeof s.pass === "number" ? s.pass : 0,
      missing: typeof s.missing === "number" ? s.missing : 0,
      warning: typeof s.warning === "number" ? s.warning : 0,
    };
  }

  const checks: RulebookCheckItem[] = [];
  if (Array.isArray(obj.checks)) {
    for (const rawCheck of obj.checks) {
      if (rawCheck && typeof rawCheck === "object") {
        const c = rawCheck as Record<string, unknown>;
        const id = typeof c.id === "string" ? c.id : "";
        const title = typeof c.title === "string" ? c.title : "";
        const status = typeof c.status === "string" ? c.status : "";
        const detail = typeof c.detail === "string" ? c.detail : "";
        const explanation =
          typeof c.explanation === "string" ? c.explanation : null;

        const refs: string[] = [];
        if (Array.isArray(c.refs)) {
          for (const r of c.refs) {
            if (typeof r === "string") refs.push(r);
          }
        }

        const citations: RulebookCitation[] = [];
        if (Array.isArray(c.citations)) {
          for (const rawCit of c.citations) {
            if (rawCit && typeof rawCit === "object") {
              const cit = rawCit as Record<string, unknown>;
              citations.push({
                ref: typeof cit.ref === "string" ? cit.ref : "",
                citation_id:
                  typeof cit.citation_id === "string" ? cit.citation_id : "",
                document_title:
                  typeof cit.document_title === "string"
                    ? cit.document_title
                    : "",
                heading: typeof cit.heading === "string" ? cit.heading : null,
                source_note:
                  typeof cit.source_note === "string" ? cit.source_note : null,
                binding_ja:
                  typeof cit.binding_ja === "string" ? cit.binding_ja : null,
              });
            }
          }
        }

        const itemBindingJa =
          typeof c.binding_ja === "string" ? c.binding_ja : null;

        checks.push({
          id,
          title,
          status,
          detail,
          explanation,
          refs,
          citations,
          binding_ja: itemBindingJa,
        });
      }
    }
  }

  const topBindingJa =
    typeof obj.binding_ja === "string" ? obj.binding_ja : null;
  const disclaimer =
    typeof obj.disclaimer === "string" ? obj.disclaimer : "";

  return {
    country,
    version_number,
    summary,
    explanations_available,
    checks,
    binding_ja: topBindingJa,
    disclaimer,
  };
}

export type AssistantRunStatus =
  | "running"
  | "waiting"
  | "done"
  | "nothing_to_do"
  | "failed";

export interface AssistantFinding {
  code: string;
  milestone_id: string;
  position: number;
  title: string;
  numbers: Record<string, unknown>;
}

export interface AssistantRunOut {
  id: string;
  status: AssistantRunStatus;
  findings: Record<string, unknown>[];
  draft_ids: string[];
  outcome: Record<string, unknown> | null;
  created_at: string;
  finished_at: string | null;
}

export function parseAssistantFindings(raw: unknown): AssistantFinding[] {
  if (!Array.isArray(raw)) return [];
  const findings: AssistantFinding[] = [];
  for (const item of raw) {
    if (item && typeof item === "object") {
      const f = item as Record<string, unknown>;
      const code = typeof f.code === "string" ? f.code : "";
      const milestone_id =
        typeof f.milestone_id === "string" ? f.milestone_id : "";
      const position = typeof f.position === "number" ? f.position : 0;
      const title = typeof f.title === "string" ? f.title : "";
      const numbers =
        f.numbers && typeof f.numbers === "object" && !Array.isArray(f.numbers)
          ? (f.numbers as Record<string, unknown>)
          : {};
      findings.push({
        code,
        milestone_id,
        position,
        title,
        numbers,
      });
    }
  }
  return findings;
}

export interface EvidencePackIn {
  milestone_id?: string | null;
  focus?: string | null;
}

export interface CitedLine {
  text: string;
  refs: string[];
}

export interface EvidencePackContent {
  summary: CitedLine[];
  timeline: CitedLine[];
  open_questions: string[];
  dropped: CitedLine[];
  droppedCount: number;
  items_sent?: number;
  events_left_out?: number;
}

function parseCitedLines(raw: unknown): CitedLine[] {
  if (!Array.isArray(raw)) return [];
  const lines: CitedLine[] = [];
  for (const item of raw) {
    if (item && typeof item === "object") {
      const obj = item as Record<string, unknown>;
      const text = typeof obj.text === "string" ? obj.text : "";
      const refs: string[] = [];
      if (Array.isArray(obj.refs)) {
        for (const r of obj.refs) {
          if (typeof r === "string" && r.trim()) {
            refs.push(r.trim());
          }
        }
      }
      if (text) {
        lines.push({ text, refs });
      }
    }
  }
  return lines;
}

export function parseEvidencePackContent(
  raw: unknown
): EvidencePackContent | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;

  const summary = parseCitedLines(obj.summary);
  const timeline = parseCitedLines(obj.timeline);

  const open_questions: string[] = [];
  if (Array.isArray(obj.open_questions)) {
    for (const q of obj.open_questions) {
      if (typeof q === "string" && q.trim()) {
        open_questions.push(q.trim());
      }
    }
  }

  const dropped = parseCitedLines(obj.dropped);
  const droppedCount = Array.isArray(obj.dropped)
    ? obj.dropped.length
    : typeof obj.dropped === "number"
    ? obj.dropped
    : 0;

  return {
    summary,
    timeline,
    open_questions,
    dropped,
    droppedCount,
    items_sent: typeof obj.items_sent === "number" ? obj.items_sent : undefined,
    events_left_out:
      typeof obj.events_left_out === "number" ? obj.events_left_out : undefined,
  };
}

export interface BreachNoticeFacts {
  milestone_id?: string;
  position?: number;
  title?: string;
  due_date: string;
  grace_days: number;
  days_overdue: number;
  last_freelancer_ref?: string | null;
  last_freelancer_activity_on?: string | null;
  has_submission?: boolean;
}

export interface BreachNoticeContent {
  subject: string;
  paragraphs: CitedLine[];
  remedies: string[];
  facts: BreachNoticeFacts | null;
  dropped: CitedLine[];
}

export function parseBreachNoticeContent(
  raw: unknown
): BreachNoticeContent | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;

  const subject = typeof obj.subject === "string" ? obj.subject : "";
  const paragraphs = parseCitedLines(obj.paragraphs);

  const remedies: string[] = [];
  if (Array.isArray(obj.remedies)) {
    for (const r of obj.remedies) {
      if (typeof r === "string" && r.trim()) {
        remedies.push(r.trim());
      }
    }
  }

  let facts: BreachNoticeFacts | null = null;
  if (obj.facts && typeof obj.facts === "object") {
    const f = obj.facts as Record<string, unknown>;
    facts = {
      milestone_id:
        typeof f.milestone_id === "string" ? f.milestone_id : undefined,
      position: typeof f.position === "number" ? f.position : undefined,
      title: typeof f.title === "string" ? f.title : undefined,
      due_date: typeof f.due_date === "string" ? f.due_date : "",
      grace_days: typeof f.grace_days === "number" ? f.grace_days : 0,
      days_overdue: typeof f.days_overdue === "number" ? f.days_overdue : 0,
      last_freelancer_ref:
        typeof f.last_freelancer_ref === "string"
          ? f.last_freelancer_ref
          : null,
      last_freelancer_activity_on:
        typeof f.last_freelancer_activity_on === "string"
          ? f.last_freelancer_activity_on
          : null,
      has_submission:
        typeof f.has_submission === "boolean" ? f.has_submission : undefined,
    };
  }

  const dropped = parseCitedLines(obj.dropped);

  return {
    subject,
    paragraphs,
    remedies,
    facts,
    dropped,
  };
}

export interface FeatureUsageOut {
  feature: string;
  runs: number;
  ok: number;
  by_status: Record<string, number>;
  ok_rate: number;
  latency_p50_ms: number;
  latency_p95_ms: number;
  avg_input_tokens: number;
  avg_output_tokens: number;
  cost_micro_usd: number;
  cost_display: string;
  reference_cost_micro_usd: number;
  reference_cost_display: string;
}

export interface UsageSummaryOut {
  since: string;
  until: string;
  features: FeatureUsageOut[];
  total_runs: number;
  total_cost_micro_usd: number;
  total_cost_display: string;
  total_reference_cost_micro_usd: number;
  total_reference_cost_display: string;
  deals_with_ai: number;
  reference_cost_per_deal_micro_usd: number;
  reference_cost_per_deal_display: string;
}

export interface TrustFactsOut {
  completed_milestones: number;
  on_time_percent: number | null;
  deals_abandoned: number;
  status: "new" | "has_history";
}

export interface ProfileOut {
  user_id: string;
  headline: string;
  skills: string[];
  languages: string[];
  currency: Currency;
  rate_min: number;
  rate_max: number;
  available_from: string;
  hours_per_week: number;
  bio: string | null;
  open_to_rescue: boolean;
  embedding_model: string | null;
  updated_at: string;
  trust: TrustFactsOut;
}

export interface ProfileIn {
  headline: string;
  skills: string[];
  languages: string[];
  currency: Currency;
  rate_min: number;
  rate_max: number;
  available_from: string;
  hours_per_week: number;
  bio: string | null;
  open_to_rescue: boolean;
}
