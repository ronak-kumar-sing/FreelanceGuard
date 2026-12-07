import { formatDate, formatMoney } from "./format";
import { DealDetailOut, EventOut } from "./types";

function actorWord(ev: EventOut, deal: DealDetailOut, myId: string): string {
  if (ev.actor_id === null || ev.actor_id === undefined) {
    return "FreelanceGuard";
  }
  if (ev.actor_id === myId) {
    return "You";
  }
  if (ev.actor_id === deal.client_id) {
    return "The client";
  }
  if (ev.actor_id === deal.freelancer_id) {
    return "The freelancer";
  }
  return "An admin";
}

function milestoneLabel(ev: EventOut, deal: DealDetailOut): string {
  const payload = ev.payload ?? {};
  if (typeof payload.position === "number") {
    return `milestone ${payload.position}`;
  }
  if (typeof payload.milestone_id === "string") {
    const match = deal.milestones.find((m) => m.id === payload.milestone_id);
    if (match) {
      return `milestone ${match.position}`;
    }
  }
  return "a milestone";
}

export function describeEvent(
  ev: EventOut,
  deal: DealDetailOut,
  myId: string
): string {
  const actor = actorWord(ev, deal, myId);
  const payload = ev.payload ?? {};
  const ms = milestoneLabel(ev, deal);

  switch (ev.event_type) {
    case "deal_created":
      return `${actor} created the deal.`;

    case "version_proposed":
      if (typeof payload.number === "number") {
        return `${actor} proposed contract version ${payload.number}.`;
      }
      return `${actor} proposed a contract version.`;

    case "version_accepted":
      if (typeof payload.number === "number") {
        return `${actor} accepted contract version ${payload.number}.`;
      }
      return `${actor} accepted the contract version.`;

    case "contract_locked": {
      const versionNumber =
        typeof payload.number === "number"
          ? payload.number
          : deal.locked_version_number ?? deal.latest_version.number;
      return `Both sides accepted version ${versionNumber}. The contract is locked.`;
    }

    case "wallet_topped_up":
      if (typeof payload.amount === "number") {
        return `${actor} topped up the wallet by ${formatMoney(
          payload.amount,
          deal.currency
        )}.`;
      }
      return `${actor} topped up the wallet.`;

    case "milestone_fund":
      return `${actor} funded ${ms}.`;

    case "milestone_submit":
      return `${actor} submitted work for ${ms}.`;

    case "milestone_approve":
      return `${actor} approved and paid ${ms}.`;

    case "milestone_request_revision":
      return `${actor} requested revisions for ${ms}.`;

    case "milestone_auto_release":
      return `${actor} released ${ms} after 7 days with no review.`;

    case "milestone_open_dispute":
      return `${actor} opened a dispute on ${ms}.`;

    case "milestone_resolve_pay":
      return `${actor} resolved the dispute and paid ${ms}.`;

    case "milestone_resolve_refund":
      return `${actor} resolved the dispute and refunded ${ms}.`;

    case "milestone_mark_ghosted":
      return `${actor} marked ${ms} as ghosted (no word from the freelancer).`;

    case "milestone_extend":
      return `${actor} extended the due date for ${ms}.`;

    case "milestone_cancel_refund":
      return `${actor} cancelled ${ms} and refunded the escrow.`;

    case "submission_created":
      return ms !== "a milestone"
        ? `${actor} uploaded a submission for ${ms}.`
        : `${actor} uploaded a submission.`;

    case "submission_checked":
      return ms !== "a milestone"
        ? `${actor} checked the submission for ${ms}.`
        : `${actor} checked a submission.`;

    case "change_requested":
      return `${actor} requested a contract change.`;

    case "change_decided":
      if (payload.decision === "accepted_revision") {
        return `${actor} accepted a change as a revision (no extra cost).`;
      }
      if (payload.decision === "accepted_new_work") {
        return `${actor} accepted a change as new work.`;
      }
      if (payload.decision === "rejected") {
        return `${actor} rejected a change request.`;
      }
      return `${actor} decided on a change request.`;

    case "rescue_started":
      return `${actor} started a rescue search.`;

    case "rescue_matched":
      return `${actor} matched rescue candidates for the deal.`;

    case "breach_notice_drafted":
      return `${actor} drafted a breach notice.`;

    case "breach_notice_sent":
      return `${actor} sent a breach notice.`;

    case "rulebook_check_created":
      return `${actor} ran a rulebook check.`;

    case "assistant_run_started":
      return `${actor} started the deal assistant.`;

    case "deal_completed":
      return "All milestones are finished. The deal is completed.";

    default: {
      const formatted = ev.event_type.replace(/_/g, " ");
      return formatted.length > 0
        ? formatted.charAt(0).toUpperCase() + formatted.slice(1)
        : "Activity";
    }
  }
}

export function pendingActions(
  deal: DealDetailOut,
  myId: string
): { dealId: string; text: string }[] {
  const actions: { dealId: string; text: string }[] = [];
  const isClient = deal.client_id === myId;
  const isFreelancer = deal.freelancer_id === myId;

  if (!isClient && !isFreelancer) {
    return actions;
  }

  if (deal.status === "draft") {
    const versionNumber = deal.latest_version.number;
    if (isClient && deal.latest_version.client_accepted_at === null) {
      actions.push({
        dealId: deal.id,
        text: `Accept contract version ${versionNumber}`,
      });
    }
    if (isFreelancer && deal.latest_version.freelancer_accepted_at === null) {
      actions.push({
        dealId: deal.id,
        text: `Accept contract version ${versionNumber}`,
      });
    }
    return actions;
  }

  if (deal.status === "locked") {
    const sortedMilestones = [...deal.milestones].sort(
      (a, b) => a.position - b.position
    );
    const now = new Date();
    const todayStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(
      2,
      "0"
    )}-${String(now.getDate()).padStart(2, "0")}`;

    for (const m of sortedMilestones) {
      if (isClient) {
        if (m.status === "draft") {
          actions.push({
            dealId: deal.id,
            text: `Fund milestone ${m.position}`,
          });
        } else if (m.status === "submitted") {
          actions.push({
            dealId: deal.id,
            text: `Review the work for milestone ${m.position}`,
          });
        } else if (m.status === "ghosted") {
          actions.push({
            dealId: deal.id,
            text: `Milestone ${m.position} is ghosted: extend, refund, dispute or start a rescue`,
          });
        }
      }

      if (isFreelancer) {
        if (m.status === "funded" || m.status === "revision") {
          let text = `Submit work for milestone ${m.position}`;
          if (m.due_date) {
            text += ` (due ${formatDate(m.due_date)})`;
            if (m.due_date.slice(0, 10) < todayStr) {
              text += " — overdue";
            }
          }
          actions.push({
            dealId: deal.id,
            text,
          });
        }
      }
    }
  }

  return actions;
}
