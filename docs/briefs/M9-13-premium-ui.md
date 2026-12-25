# Briefs M9-13a–e — Premium UI (navy + brass)

- **Milestone:** M9 follow-up (Phase 3 product). Frontend only.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Order:** a first. Then b, c, d and e, which edit different files, each in its own Git worktree. Every slice is checked before it is merged.
- **Decision from Jyoti (2026-12-26):** install the UI UX Pro Max skill, make the app look premium.
  Look: **navy + brass**. Font: **Manrope** (it has ₹, ¥ and equal-width digits).

## Already done by Claude (setup, not screens)

- Skill `ui-ux-pro-max` (nextlevelbuilder/ui-ux-pro-max-skill, MIT, commit 320c80e) read, checked and
  installed for Claude and in `.agents/skills/` (local, not in Git).
- Package `@expo-google-fonts/manrope`, loaded in `src/app/_layout.tsx`. `font-medium`,
  `font-semibold` and `font-bold` choose the right font file (see `tailwind.config.js`).
- Theme tokens in `src/tailwind.css`, the same values as hex in `src/lib/theme.ts` (`colors`).
- A script replaced every raw `slate/indigo/emerald/amber/rose/purple` class and hex colour with tokens.

## The design

**Idea:** the most important fact in this product is *where the money is*. So one strong thing on the
screen: a navy **money panel** with the amount held in escrow. Everything around it stays quiet.

| Token | Use |
| --- | --- |
| `bg-ink`, `text-ink-foreground`, `text-ink-muted`, `border-ink-border` | the money panel and the login header only |
| `brass-bright` (on ink), `brass` / `bg-brass-soft` (on light) | escrow money and locked contracts only |
| `bg-primary` | the one main action on a screen, selected chips |
| `bg-background` / `bg-card` / `border-border` | page / surface / hairline |
| `success`, `warning`, `destructive` (+ `-soft`) | paid / waiting / dispute and danger |

- **Type:** page title `text-[26px] leading-8 font-bold tracking-tight`; section title
  `text-base font-semibold text-foreground` in sentence case (no uppercase labels); body `text-sm`;
  smallest text `text-xs`. Money always has `style={{ fontVariant: ["tabular-nums"] }}`.
- **Fewer boxes:** a list is ONE surface (`bg-card rounded-2xl border border-border overflow-hidden`)
  with hairlines between rows, not a card per row. No icon in a tinted square beside every title.
  No box inside a box inside a box: inside a card use space and hairlines.
- **Shadows:** none on surfaces, only the border. **Space:** 4-point grid; 24–32 px between sections,
  8–12 px inside a group.
- **Touch:** every tap target is at least 44 px high, with visible pressed feedback that does not move
  the layout. **Motion:** none, except what the library parts already do.

## Rules for every slice (paste into every worker prompt)

You edit FreelanceGuard's Expo app in `apps/mobile/` (Expo SDK 58, Expo Router, TypeScript strict,
NativeWind 4 + Tailwind CSS 3). Read `.agents/skills/ui-ux-pro-max/references/pro-rules.md`,
`.agents/skills/expo-design-system/SKILL.md`, `tailwind.config.js`, `src/tailwind.css`,
`src/lib/theme.ts`, `src/components/ui.tsx` and "The design" above first. **Use only file tools; never
run a shell command.** If `.agents/rules/freelanceguard-frontend.md` still says slate or indigo, this
brief wins.

- Edit only the files the slice names. Never edit `src/components/reusables/*`, config files,
  `package.json`, `backend/`. No new packages. Never read `.env`.
- Colours: only theme classes, or `colors.*` from `@/lib/theme` for colour props. No hex, no raw
  Tailwind palette (`slate-500`), no gradients, no emoji or text symbols as icons (use `Icon`).
- `Text` always comes from `@/components/reusables/text`, never from `react-native`. A nested `Text`
  needs its own size class. Never set `fontWeight` in a style.
- Join class names with `cn()`. A `Pressable` needs `accessibilityRole` and, if it has only an icon,
  an `accessibilityLabel`.
- **Do not change behaviour:** keep every API call, state variable, handler, condition, validation,
  error message, `accessibilityLabel` and the meaning of every text, unless the slice says otherwise.
  Keep every AI warning, "advice only", "simulated" and "fake data" notice visible.
- Must fit 360 px wide with no sideways scrolling, and look right at 1280 px.
- At the end, list every changed file with one line each.

---

## M9-13a — Shared parts

**Edit:** `src/components/ui.tsx`, `src/components/icon.tsx`. **Create:** `src/components/money-panel.tsx`,
`src/components/milestone-track.tsx`.

1. `ui.tsx`: keep every export and prop (other screens use them). Restyle:
   - `Screen`: content `max-w-[720px]`, padding `px-4 pt-5 sm:px-6 sm:pt-8`, bottom `pb-16`. Add optional
     `wide?: boolean` → `max-w-[960px]`.
   - `Card`: `rounded-2xl border border-border p-4 sm:p-5 shadow-none`. With `onPress`:
     `accessibilityRole="button"` and `active:bg-muted` on the card instead of opacity.
   - `H1`, `H2` as in Type above (`H2` is `text-lg font-semibold`). `SectionTitle`: sentence case,
     `text-base font-semibold text-foreground`, no uppercase or tracking; the icon stays optional.
   - `Badge`: a borderless soft pill (`border-transparent`, `px-2.5 py-1`, `text-xs font-semibold`). Tones:
     `locked`, `funded` → brass (`bg-brass-soft`, `text-brass`); `invited`, `matched` → accent;
     the amber group → warning; the emerald group → success; the rose group → destructive; the rest →
     muted. Show a 12 px `lock` icon before the text for `locked` only.
   - `Button`: md is `min-h-12 rounded-xl`, sm is `min-h-11 rounded-lg px-3`. `secondary` has `bg-card
     border-input`. Add variant `"ghost"` (library `ghost`, text and icon `text-primary`). Keep all
     accessibility props.
   - `StatTile`: label over value, no icon circle (accept `icon` and `tone` but only colour the value:
     emerald → `text-success`, rose → `text-destructive`, others `text-foreground`).
   - `EmptyState`: no tinted circle; a 28 px icon in `colors.mutedForeground`, title, children.
   - New `ListGroup` (`children`, `className?`): one surface with a hairline between children (use
     `React.Children.toArray`). New `ListRow` (`title`, `subtitle?`, `left?`, `right?`, `onPress?`,
     `accessibilityLabel?`, `children?`): min height 56, `px-4 py-3.5`, a chevron only when it has
     `onPress`, `active:bg-muted`.
2. `icon.tsx`: add `menu_account` (ios `person.crop.circle`, android `account_circle`), `back`
   (`chevron.left` / `chevron_left`), `link` (`link` / `link`), `swap` (`arrow.left.arrow.right` /
   `swap_horiz`). Default colour `colors.mutedForeground`.
3. `money-panel.tsx`: `MoneyPanel({ label, amount, segments, note, className })`. A `bg-ink rounded-2xl p-5`
   panel. Label `text-sm text-ink-muted` with a 14 px brass-bright lock icon; amount
   `text-[34px] leading-10 font-bold text-ink-foreground` with tabular digits, `numberOfLines={1}` and
   `adjustsFontSizeToFit`. Then a **money rail**: one 6 px high row of rounded segments with 3 px gaps,
   each segment's `flex` equal to its value (leave out zero values; if all are zero, one empty
   `bg-ink-border` bar). Under it, a legend: one column per segment (zero values too) with a small dot,
   its name `text-xs text-ink-muted` and its amount `text-sm font-semibold text-ink-foreground`. Segment type:
   `{ key: string; label: string; value: number; text: string; tone: "paid" | "escrow" | "open" }`; `value` sets the
   width, `text` is the formatted money. Tones: `escrow` = `bg-brass-bright`, `paid` = `bg-ink-foreground`,
   `open` = `bg-ink-border`. `note` is an optional small line in `text-ink-muted`. The rail is hidden from
   screen readers because the legend says the same thing.
4. `milestone-track.tsx`: `MilestoneTrack({ statuses, className })`: one equal 4 px segment per milestone
   status with 3 px gaps: paid → `bg-success`; funded → `bg-brass-bright`; submitted, revision →
   `bg-warning`; disputed, ghosted → `bg-destructive`; others → `bg-border`. It has `accessibilityRole="image"`
   and a label like "1 of 2 milestones paid".

## M9-13b — Navigation: tab bar, one header, account sheet

**Edit:** `src/app/_layout.tsx`, `src/components/user-switcher.tsx`, `src/components/demo-banner.tsx`,
`src/components/verify-banner.tsx`. **Create:** `src/app/(tabs)/_layout.tsx`.
Claude already moved `index`, `activity`, `invites`, `summary` and `profile` into `src/app/(tabs)/`. The
addresses (`/`, `/activity`, `/invites`, `/summary`, `/profile`) stay the same.

1. `(tabs)/_layout.tsx`: `Tabs` from `expo-router/js-tabs`. Five tabs in this order: Deals (`work`), Activity (`activity`),
   Invites (`invites`), Summary (`summary`), Profile (`profile`). Bottom bar on a phone; at width ≥ 900 use
   `tabBarPosition: "left"`. Active colour `colors.primary`, inactive `colors.mutedForeground`, label font
   `Manrope_600SemiBold` 11 px, `colors.card` background, a hairline top border in `colors.border`, no shadow. Respect the safe area.
2. The header: the native headers of `Tabs` and `Stack` with the same style (`colors.background`, no shadow,
   title font `Manrope_700Bold` 17 px, tint `colors.primary`). On tabs the title is "FreelanceGuard", left
   aligned, with a 20 px `shield` icon in `colors.primary`. On stack pages the title is the page's own title
   ("Deal", "New deal", …) with the normal back button. `headerRight` on every signed-in page is the
   account button. The `(tabs)` screen in the Stack has `headerShown: false`. Login, sign up and verify email
   have no header. Add `unstable_settings = { initialRouteName: "(tabs)" }` so a directly opened deal page
   still has a back button.
3. Keep the login redirects in `screenLayout` exactly as they work now. Remove the full-width
   `<UserSwitcher />` strip. Keep `VerifyBanner` and `DemoBanner` on every page, but only once per page (not
   twice on tab pages).
4. `user-switcher.tsx` now exports `AccountButton`: a 44 px round button with the user's initial
   (`accessibilityLabel` "Account, signed in as {name}") that opens a bottom sheet (`Modal`, transparent,
   `animationType="slide"`, a dark scrim that closes it when tapped, `rounded-t-3xl bg-card`, max width 480
   and centred on wide screens, closes with Escape and Android back through `onRequestClose`). In the sheet:
   name and role; "Switch demo account" with one `ListRow` per demo user and a check on the active one (keep the
   invited-candidate row and its remove action); "AI usage" for admins; "Log out". Keep every handler
   and condition from today. Close the sheet before navigating or switching.
5. `demo-banner.tsx`: a quiet 24 px strip, `bg-brass-soft`, `text-brass text-xs font-medium`, same two texts.
   `verify-banner.tsx`: `bg-accent`, same texts and actions, buttons at least 44 px high.

## M9-13c — Deals home and deal page

**Edit:** `src/app/(tabs)/index.tsx`, `src/app/deals/[id].tsx`.

1. Home:
   - `H1` "Deals" with the refresh button. Remove the four `ActionTile`s (the tab bar replaces them).
   - When there is at least one deal: a `MoneyPanel` per currency from `summarize(deals, user.id)` in
     `@/lib/summary` (read it first): label "Held in escrow", amount = escrow value, segments Paid, In escrow,
     Not funded yet (= contract value − paid − escrow − refunded, never below 0). Add ", {currency}" to the
     label only when there is more than one currency. Note: "Simulated money".
   - When `pendingCount > 0`: a `ListRow` in a `ListGroup`: "1 thing needs you" / "{n} things need you",
     subtitle "Open Activity", goes to `/activity`.
   - `SectionTitle` "Your deals" and, for the client, the `New deal` button on the right (sm). The deals are
     one `ListGroup`: title (2 lines at most) with the `Badge`; then the price in bold and
     "{paid} of {n} paid"; then `MilestoneTrack`; then the role and country/currency in `text-xs`. The whole row opens the
     deal. Keep skeletons, the empty state and the errors.
2. Deal page, top to bottom:
   - Title block with no card: deal title as `H1`, `Badge`, and one line "JP · JPY · You are the client". The
     refresh becomes an `IconButton`. Remove the "Deal" heading (the header says it).
   - `MoneyPanel`: label "Held in escrow", amount = `totalEscrow`, segments: "Client wallet" (open),
     "Escrow" (escrow), "Freelancer" (paid) from `balances`. Note: "Simulated ledger: no real money moves."
     Under it (client and locked only) the top-up row, now with the library `Input` (44 px+) and a visible label. Keep the transfer notice.
   - Contract: one card: "Contract version N", when locked a brass lock badge "Locked", total price, both
     acceptance dates, the hash in `font-mono text-xs`, the accept button, and the explanation.
   - Then the drafts card, handover, rescue (use `Icon` `document`, `link` and `warning` instead of 📄 🔗 ⚠️ ✓).
   - **Milestones as a timeline:** a left rail (a 28 px circle with the position number, or a `check` icon in
     success when paid, and a line joining the circles) and the milestone on the right in a card. Inside:
     title and badge, price and due date, "Done when" as plain lines (no grey box), then the existing panels
     and actions with hairlines between them. "Open a dispute" becomes a `ghost` button with destructive
     text; the confirm step keeps its red box.
   - Deal tools and the Trust card: same logic, with a plain `Icon` + text for the verified state.

## M9-13d — Activity, Invites, Summary, Profile

**Edit:** `src/app/(tabs)/{activity,invites,summary,profile}.tsx`.

- Remove the "Deals" button in each page header (the tab bar does this) and make Refresh an `IconButton`.
- Activity: "Needs your action" as one `ListGroup` with a warning icon on the left; "Recent activity" as one
  `ListGroup` where the icon has no circle, text `text-sm font-medium`, deal title and time in `text-xs`.
- Invites: keep every text and rule. One card per invite is right here; use hairlines, not inner boxes.
- Summary: a `MoneyPanel` per currency (In escrow as the main amount; segments as on the home page) and
  below it a 2-column block of `StatTile`s for Contract value and Refunded; then "Deals" and "Milestones by status" as cards with the bars.
  Leave out bar rows whose count is 0; if all are 0, say "None yet."
- Profile: three cards in this order: Trust, Profile details, Work terms (currency, rates, dates, hours, rescue
  switch). Same fields, state and validation. Save stays last. Selected skills show a check icon.

## M9-13e — Login, forms and AI tools

**Edit:** `src/app/{login,signup,verify-email,inbox,admin-usage}.tsx`, `src/app/deals/new.tsx`,
`src/app/rescue/[dealId].tsx`, `src/components/{breach-notice,change-requests,deal-assistant,dispute-panel,drafts-card,review-actions,rulebook-check,submission-report,submit-work}.tsx`.

- Login: a `bg-ink` block at the top (safe area included) with the shield icon in brass-bright, "FreelanceGuard",
  and one line: "Contracts and escrow for freelance work." Below it the form and then the demo accounts as a `ListGroup` with the
  loading state per row. Sign up uses the same top block.
- Every raw `TextInput` becomes the library `Input` or `Textarea` (`h-12 rounded-xl`, `min-h-[96px]` for long
  text) with the same props and a visible `Label`.
- New deal: number the three real steps (paste the chat, check the draft, create) as section titles. Same logic.
- Rescue page and AI tools: replace grey inner boxes with hairlines and space; keep tinted boxes only for
  results that need attention (warning, destructive, success). Every AI result keeps its "advice only" text
  and its `ai` icon in `colors.primary`. Replace "✓ Invited" with an icon + "Invited".
- Buttons: one primary action per card, the others secondary or ghost.

## M9-13f — Polish after the browser review

Claude looked at every screen at 360, 375 and 1280 px as Asha, Kenji and Admin. Fix only the
points below. Keep every API call, handler, condition and accessibility label as it is.

**`src/app/(tabs)/_layout.tsx`**
1. Phone tab bar: the labels are cut off at the bottom edge (web, 375 px). Give the bottom bar an
   explicit height that fits icon + label: `height: 60 + insets.bottom`, `paddingTop: 6`,
   `paddingBottom: insets.bottom + 6`, with `useSafeAreaInsets()` from
   `react-native-safe-area-context` (already installed). Set `tabBarLabelStyle.lineHeight` to 14.
2. Wide screens (side bar): the active tab is the library's bright blue. Set
   `tabBarActiveBackgroundColor: colors.accent` and `tabBarInactiveBackgroundColor: "transparent"`
   for the side bar only. Side bar `width: 220`, `minWidth: 220`, `paddingTop: 12`, no top border.
   Side bar labels use `fontSize: 14`, `lineHeight: 20`.

**`src/app/_layout.tsx`**
3. The account button touches the right edge on Stack pages. Wrap it in `<View className="mr-4">`.
   In the tabs header also use `mr-4`, so the button does not move between pages.
4. The console warns that `unstable_settings.initialRouteName` is deprecated. Rename the key to
   `anchor`.

**`src/components/money-panel.tsx`**
5. Legend labels stay on one line (`numberOfLines={1}`), so the three amounts line up.

**`src/lib/summary.ts` + Home + Summary**
6. Home and Summary each have their own copy of `notFundedValue`. Move it into `summary.ts` as a
   new field `notFundedValue` on `CurrencySummary`, filled inside `summarize()`: the prices of
   `draft` milestones in deals that are not cancelled, plus the whole `total_price` of a deal with
   status `draft` that has no milestones yet (its contract is not locked). Delete both copies.
7. Label: "Not funded" (not "Not funded yet").
8. When there are two currencies, only the last panel shows the note "Simulated money".

**`src/app/(tabs)/index.tsx`**
9. A draft deal has no milestones yet and shows "0 of 0 paid". Show "Not locked yet" when
   `deal.milestones.length === 0`.
10. Put the "things need you" row above the money panels. It is the first thing to act on.

**`src/app/(tabs)/summary.tsx`**
11. Status bar colours must match `MilestoneTrack` and `Badge`: funded = `bg-brass-bright`,
    locked = `bg-brass-bright`.

**`src/app/(tabs)/activity.tsx`**
12. Times look like "26/12/2026, 01:45:48". Show "26 Dec 2026, 01:45" with a new helper
    `formatDateTime(iso)` in `src/lib/format.ts` (`Intl.DateTimeFormat("en-GB", …)`, local time,
    24-hour clock, no seconds). Keep the same handling of an invalid date.

**`src/app/deals/[id].tsx`**
13. The money panel mixes this deal's escrow with wallets that cover *all* deals, so the three
    numbers do not add up to the contract. Use the same three segments as Home, only for this deal
    (from `deal.milestones`): Paid, In escrow, Not funded. Reuse `summarize([deal], user.id)[0]`.
    The big number stays the escrow total from `balances`.
14. Under the panel show the two wallets as a small facts row (`text-xs` label, `text-sm
    font-semibold` amount): "Client wallet", "Freelancer wallet", and a muted line "Wallets cover
    all of a person's deals." Keep the note "Simulated ledger: no real money moves." in the panel.
15. "Open a dispute" has extra space on its left. Add `-ml-3 self-start` so its text lines up with
    the card text.

**One main button per screen**
16. The deal page has too many navy buttons. "Check the contract against the law"
    (`rulebook-check.tsx`) and "Run the Deal Assistant" (`deal-assistant.tsx`) become
    `variant="secondary"`.
17. `dispute-panel.tsx`: "Pay the freelancer" and "Refund the client" must look equal, because the
    app must not push the admin to one side. Both `variant="secondary"`.

**Inputs**
18. Inputs inside white cards look grey, but text areas look white. Use `bg-card` on both: in
    login, signup, new deal, profile and any other screen where an `Input` has `bg-background`.
