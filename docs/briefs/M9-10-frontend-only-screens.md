# Briefs M9-10a, M9-10b, M9-10c — frontend-only screens for the 🟡 modules

- **Milestone:** M9 follow-up (Phase 3 product). Report modules marked 🟡: User profiles, Notifications,
  Analytics and reporting. Design doc FR-5/FR-6 (profile), FR-31/FR-32 (notifications, in-app only),
  FR-36 (show new users as "new"), FR-48 (user summary).
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Status:** ready to run, one slice at a time, in the order a → b → c.
- **Decision from Jyoti (2026-12-07):** change the frontend only. No backend, database, test or
  dependency changes. Clerk login and KYC are not part of this.

## Rules for every slice (paste into every worker prompt)

You are editing FreelanceGuard's Expo app in `apps/mobile/` (Expo SDK 58, Expo Router, TypeScript strict,
NativeWind classes). You can read and edit files only. **Use only your file tools. Never try to run a
shell command: it will be denied and your run will stop.** Read only files inside the workspace.

- Edit only the files the slice names. **Never edit anything in `backend/`**, `package.json`,
  `package-lock.json`, or any config file. No new npm packages. No AsyncStorage.
- Reuse what exists: `Screen, Card, H1, H2, Muted, Badge, Button, ErrorBox, Loading` from
  `src/components/ui.tsx`; `api` and `ApiError` from `src/lib/api.ts`; `useSession` from
  `src/lib/session.tsx`; `formatMoney, formatDate, toMinorUnits, fromMinorUnits` from `src/lib/format.ts`;
  types from `src/lib/types.ts` (add new interfaces there only if the slice says so).
- Match the style of `src/app/index.tsx` and `src/app/invites.tsx`: `useFocusEffect` to load, a
  `Loading` state, an `ErrorBox` on error, simple English labels, no emoji.
- Money is an integer in minor units. Always show it with `formatMoney(amount, currency)`.
- Every screen must work on web and Android. Keep text readable on a 360 px wide phone.
- All sample text is fake. No real names, emails or phone numbers.
- Do not change how existing screens behave. Only add the buttons the slice asks for.
- When done, list every file you changed with one line each.

---

## M9-10a — Profile screen (FR-5, FR-6, FR-36)

**Existing API (do not change):**
- `GET /me/profile` → `ProfileOut`, or **404** when the user has no profile yet.
- `PUT /me/profile` with `ProfileIn` → `ProfileOut`. It computes an embedding with the local AI, so it
  can take 5–30 seconds; it can also fail with 429 (AI rate limit) or 403.

```ts
interface TrustFactsOut { completed_milestones: number; on_time_percent: number | null;
  deals_abandoned: number; status: "new" | "has_history"; }
interface ProfileOut { user_id: string; headline: string; skills: string[]; languages: string[];
  currency: Currency; rate_min: number; rate_max: number; available_from: string; /* YYYY-MM-DD */
  hours_per_week: number; bio: string | null; open_to_rescue: boolean; embedding_model: string | null;
  updated_at: string; trust: TrustFactsOut; }
interface ProfileIn { headline: string; skills: string[]; languages: string[]; currency: Currency;
  rate_min: number; rate_max: number; available_from: string; hours_per_week: number;
  bio: string | null; open_to_rescue: boolean; }
```
Server rules: headline 1–120 chars; skills 1–10; languages 1–5; rate_min > 0 and rate_max > 0 (minor
units); hours_per_week 1–60; bio up to 1000 chars.

**Build:**
1. Add `TrustFactsOut`, `ProfileOut`, `ProfileIn` to `src/lib/types.ts`.
2. New screen `src/app/profile.tsx`, title "My profile":
   - **Trust card** at the top (only when a profile exists): "Completed milestones", "On time"
     (`on_time_percent` + "%", or "—" when null), "Deals abandoned". If `trust.status === "new"`, show
     a `Badge` "New freelancer" and the line "Fewer than two completed milestones, so no score yet."
   - **Form**: headline, skills (tap-to-toggle chips from `SKILLS` in `src/lib/skills.ts`, max 10),
     languages (comma-separated text, trimmed, 1–5), currency (two chips: INR, JPY), rate min and rate
     max as **whole rupees/yen** in the input, converted with `toMinorUnits` before sending and shown
     with `fromMinorUnits` when loading, available from (YYYY-MM-DD text input), hours per week, bio
     (multi-line, counter "n/1000"), and a switch or two chips "Open to rescue invites: Yes / No".
   - Check the rules above in the screen before sending and show a clear message next to the field.
   - On 404, show an empty form with the heading "Create your freelancer profile".
   - Save button "Save profile". While saving show "Saving… the local AI updates your matching
     profile (up to 30 seconds)." On success show "Saved" and the new `updated_at` with `formatDate`.
   - On error show the `ApiError` message in an `ErrorBox`.
3. `src/app/_layout.tsx`: add `<Stack.Screen name="profile" options={{ title: "My profile" }} />`
   next to the other screens. Nothing else in that file changes.
4. `src/app/index.tsx`: add one secondary `Button` "Profile" in the header row, before "My invites",
   that does `router.push("/profile")`. Change the button row's class from
   `flex-row items-center gap-2` to `flex-row flex-wrap items-center gap-2` so the buttons wrap on a phone.

**Edit only:** `src/lib/types.ts`, `src/app/profile.tsx` (new), `src/app/_layout.tsx`, `src/app/index.tsx`.

---

## M9-10b — Activity screen: in-app notifications (FR-31, FR-32, in-app only)

**Existing API (do not change):** `GET /deals` → `DealDetailOut[]`; `GET /deals/{id}/events` →
`EventOut[]` (hash-chained event log). Event types that exist today and their payloads:
`deal_created`, `version_proposed`, `version_accepted`, `contract_locked` (`{number}`),
`wallet_topped_up`, `milestone_fund` / `milestone_submit` / `milestone_approve` /
`milestone_request_revision` / `milestone_auto_release` / `milestone_open_dispute` /
`milestone_resolve_pay` / `milestone_resolve_refund` / `milestone_mark_ghosted` / `milestone_extend` /
`milestone_cancel_refund` (all with `{position, from_status, to_status, milestone_id}`),
`submission_created`, `submission_checked`, `change_requested`, `change_decided`, `rescue_started`,
`rescue_matched`, `breach_notice_drafted`, `breach_notice_sent`, `rulebook_check_created`,
`assistant_run_started`, `deal_completed`.

**Build:** new file `src/lib/activity.ts` with pure functions (no React), and a screen.

1. `src/lib/activity.ts`:
   - `describeEvent(ev: EventOut, deal: DealDetailOut, myId: string): string` — one plain sentence.
     Actor word: "You" when `ev.actor_id === myId`, "The client" when it is `deal.client_id`, "The
     freelancer" when it is `deal.freelancer_id`, "FreelanceGuard" when null (timers). Examples:
     `milestone_fund` → "The client funded milestone 1."; `milestone_submit` → "The freelancer
     submitted work for milestone 2."; `milestone_approve` → "You approved and paid milestone 1.";
     `milestone_mark_ghosted` → "FreelanceGuard marked milestone 2 as ghosted (no word from the
     freelancer)."; `milestone_auto_release` → "FreelanceGuard released milestone 1 after 7 days with no
     review."; `contract_locked` → "Both sides accepted version 1. The contract is locked.". Any unknown
     type → the type with `_` replaced by spaces and a capital first letter.
   - `pendingActions(deal: DealDetailOut, myId: string): { dealId: string; text: string }[]` — what
     **this user** must do now, from the deal state only:
     - draft deal, I am the client and `latest_version.client_accepted_at` is null → "Accept contract
       version N"; same for the freelancer with `freelancer_accepted_at`;
     - locked deal, I am the client: milestone `draft` → "Fund milestone N"; `submitted` → "Review the
       work for milestone N"; `ghosted` → "Milestone N is ghosted: extend, refund, dispute or start a
       rescue";
     - locked deal, I am the freelancer: milestone `funded` or `revision` → "Submit work for milestone
       N" (add " (due " + formatDate(due_date) + ")"), and if `due_date` is before today add " — overdue".
2. New screen `src/app/activity.tsx`, title "Activity":
   - Load `/deals`, then the events of every deal with `Promise.all`. If one deal's events fail, skip it
     and show one small `Muted` line "Some activity could not be loaded."
   - Section **"Needs your action"**: all `pendingActions` across deals, each row shows the deal title,
     the text, and is pressable → `router.push("/deals/" + dealId)`. Empty state: "Nothing needs you
     right now."
   - Section **"Recent activity"**: all events from all deals, newest first (`created_at`), at most 50.
     Each row: `describeEvent` text, the deal title in `Muted`, and the date and time
     (`new Date(created_at).toLocaleString()`). Pressable → the deal page.
   - A "Refresh" button. A `Muted` footer line: "In-app notifications. Push notifications are not built
     yet."
3. `src/app/_layout.tsx`: add `<Stack.Screen name="activity" options={{ title: "Activity" }} />`.
4. `src/app/index.tsx`: add a secondary `Button` "Activity" in the header row, before "Profile". If the
   deals list is loaded, show the count of pending actions in the title, for example "Activity (2)",
   computed with `pendingActions` from the deals already loaded (no extra API call).

**Edit only:** `src/lib/activity.ts` (new), `src/app/activity.tsx` (new), `src/app/_layout.tsx`,
`src/app/index.tsx`.

---

## M9-10c — My summary screen: user analytics (FR-48)

**Existing API (do not change):** `GET /deals` → `DealDetailOut[]`; `GET /deals/{id}/balances` →
`BalancesOut` (`escrow` is a map of milestone id → amount); `GET /me/profile` (404 if none) for trust
facts.

**Build:**
1. New file `src/lib/summary.ts` with a pure function
   `summarize(deals: DealDetailOut[], myId: string)` that returns, **per currency** (INR and JPY are
   never added together):
   - deals as client and as freelancer;
   - deal count by status (`draft`, `locked`, `completed`, `cancelled`);
   - milestone count by status (all 9 statuses, zero ones left out);
   - total contract value (`total_price`), value **paid** (sum of `price` of milestones with status
     `paid`), value **in escrow** (sum of `price` of milestones `funded`, `submitted`, `revision`,
     `disputed`, `ghosted`), value **refunded** (`refunded`);
   - open disputes (milestones `disputed`) and ghosted milestones.
2. New screen `src/app/summary.tsx`, title "My summary":
   - A row of 4 stat cards per currency: "Contract value", "Paid", "In escrow", "Refunded"
     (`formatMoney`). Then "Deals" (client / freelancer, and by status) and "Milestones by status"
     as simple rows with a horizontal bar whose width is the share of the largest count (a `View` with a
     percentage width; no chart library).
   - "Trust" card from `/me/profile` trust facts when the profile exists (same rules as M9-10a: "New
     freelancer" under two completed milestones); hide the card on 404.
   - If `session.user.isAdmin`, a secondary `Button` "AI usage (admin)" → `router.push("/admin-usage")`.
   - Footer `Muted`: "Money is simulated. Amounts come from your own deals only."
3. `src/app/_layout.tsx`: add `<Stack.Screen name="summary" options={{ title: "My summary" }} />`.
4. `src/app/index.tsx`: add a secondary `Button` "My summary" in the header row, after "Activity".

**Edit only:** `src/lib/summary.ts` (new), `src/app/summary.tsx` (new), `src/app/_layout.tsx`,
`src/app/index.tsx`.

---

## Acceptance checks (supervisor, after each slice)

1. `git diff --stat` shows only the files the slice allows. Nothing under `backend/`.
2. `cd apps/mobile && npx tsc --noEmit -p .` passes.
3. `cd apps/mobile && npx expo export --platform web --output-dir /private/tmp/claude-501/s/874822737390/scratchpad/fg-web-check`
   builds (delete that folder after). Do not commit. Report the diff summary and the check output.
