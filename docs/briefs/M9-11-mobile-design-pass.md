# Briefs M9-11a–d — mobile-first design pass (icons, layout, My invites guide)

- **Milestone:** M9 follow-up (Phase 3 product). Frontend only.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Order:** a → b → c → d, one slice per run. Each slice is checked before the next starts.
- **Decision from Jyoti (2026-12-07):** "according to mobile screen and proper graphic design", use a
  UI library, install proper frontend skills, fix My invites. Frontend only, no backend change.
- **Library:** `expo-symbols` (already installed, made by Expo). SF Symbols on iOS, Material Symbols
  on Android and web. Its icon font ships inside `node_modules` (`@expo-google-fonts/material-symbols`),
  so it works offline. **No new npm package.** `@expo/ui` is not used here: the demo runs on the web.
- **Skills for the worker (local copies, gitignored):** `.agents/skills/expo-design-system`,
  `expo-native-ui`, `expo-ui`, `expo-router`, `expo-animation`, `frontend-design`; rule file
  `.agents/rules/freelanceguard-frontend.md`.

## Problems found (375 × 812 phone window, 2026-12-07)

1. Home header: 6 buttons in one row run off the right edge. "My invites", "Refresh" and "New deal"
   cannot be seen or tapped on a phone.
2. Top chrome (title bar, "Signed in as…" row, demo pills, demo strip) uses about 200 px.
3. No icons anywhere; every screen is text buttons and white boxes.
4. **My invites is always empty for Asha, Kenji and Admin.** Rescue invites only go to the *other*
   freelancers that the AI matched. The screen only says "No rescue invites." with no way forward.

## Rules for every slice (paste into every worker prompt)

You are editing FreelanceGuard's Expo app in `apps/mobile/` (Expo SDK 58, Expo Router, TypeScript
strict, NativeWind classes). Read `.agents/rules/freelanceguard-frontend.md` and the skills it names
first. You can read and edit files only. **Use only your file tools. Never try to run a shell
command: it will be denied and your run will stop.**

- Edit only the files the slice names. Never edit `backend/`, `package.json`, lock files or config.
  No new npm packages.
- **Visual and layout changes only.** Keep every API call, state variable, handler, route, condition
  and piece of text meaning the same, unless the slice says to change it. Keep all existing exports
  of `ui.tsx` with the same props (you may add optional props).
- Phone first: no horizontal overflow at 360 px width. Rows of buttons use `flex-wrap` or a grid.
  Text must wrap (`flex-1`, `min-w-0`), never be cut off.
- Icons only through `Icon` from `src/components/icon.tsx`, never emoji.
- When done, list every file you changed with one line each.

---

## M9-11a — Icon component and design-system parts

**Edit only:** `src/components/icon.tsx` (new), `src/components/ui.tsx`.

1. `src/components/icon.tsx`:
   - `import { SymbolView } from "expo-symbols";`
   - A const map `ICONS` from our own icon name to `{ ios, android }` symbol names. Use exactly these
     (all checked to exist):

     | name | ios (SF Symbol) | android/web (Material) |
     | --- | --- | --- |
     | home | house | home |
     | activity | bell | notifications |
     | profile | person.crop.circle | account_circle |
     | invites | envelope | mail |
     | refresh | arrow.clockwise | refresh |
     | add | plus | add |
     | summary | chart.bar | bar_chart |
     | shield | shield.lefthalf.filled | shield |
     | inbox | tray | inbox |
     | dispute | hammer | gavel |
     | lock | lock.fill | lock |
     | check | checkmark.circle.fill | check_circle |
     | clock | clock | schedule |
     | warning | exclamationmark.triangle.fill | warning |
     | search | magnifyingglass | search |
     | wallet | wallet.bifold | account_balance_wallet |
     | money | banknote | payments |
     | rescue | lifepreserver | support |
     | invite_person | person.badge.plus | group_add |
     | chevron | chevron.right | chevron_right |
     | logout | rectangle.portrait.and.arrow.right | logout |
     | edit | pencil | edit |
     | verified | checkmark.seal.fill | verified |
     | history | clock.arrow.circlepath | history |
     | send | paperplane | send |
     | close | xmark | close |
     | document | doc.text | description |
     | ai | sparkles | auto_awesome |
     | people | person.2 | group |
     | work | briefcase | work |

   - `export type IconName = keyof typeof ICONS;`
   - `export function Icon({ name, size = 20, color = "#475569" }: { name: IconName; size?: number; color?: string })`
     returns `<SymbolView name={{ ios: ICONS[name].ios, android: ICONS[name].android, web: ICONS[name].android }} size={size} tintColor={color} />`.
     Mark it decorative for screen readers (`accessibilityElementsHidden`, `importantForAccessibility="no-hide-descendants"`).
   - Type the map with `as const satisfies Record<string, { ios: SFSymbol; android: AndroidSymbol }>`
     only if those types can be imported from `expo-symbols`; otherwise use `as const` and let
     `SymbolView`'s own prop type check the names.
2. `src/components/ui.tsx` (keep every existing export and prop):
   - `Screen`: page padding `px-4 pt-4` on phones, `sm:px-6 sm:pt-6`; keep `max-w-[960px]` and `pb-12`.
   - `Card`: `rounded-2xl`, `border-slate-200/80`, `p-4 sm:p-5`, keep `shadow-sm`. Pressable cards
     get `active:bg-slate-50`.
   - `Button`: add optional `icon?: IconName` (shown left of the title, size 18, white on primary and
     danger, slate-600 on secondary, slate-400 when disabled) and optional `size?: "md" | "sm"`
     (`md` = `min-h-[44px] px-4`, `sm` = `min-h-[36px] px-3`). Add `accessibilityRole="button"` and
     `accessibilityState={{ disabled: isDisabled, busy: loading }}`.
   - New `IconButton({ icon, label, onPress, loading, disabled })`: a 44 × 44 round secondary button
     showing only the icon; `accessibilityLabel={label}`.
   - New `EmptyState({ icon, title, children })`: centred, an icon in a 56 px indigo-50 circle
     (icon indigo-600, size 28), `title` as a semibold slate-900 line, then `children` (text and
     buttons) with `gap-3`. Used inside a `Card`.
   - New `SectionTitle({ title, icon?, right? })`: a row with an optional slate-500 icon, an
     uppercase `text-xs font-semibold tracking-wide text-slate-500` title, and an optional `right`
     node at the far end.
   - New `ActionTile({ icon, title, subtitle?, count?, onPress })`: a pressable tile for a 2-column
     grid on phones: white, `rounded-2xl`, border, `p-3`, `min-h-[72px]`, an icon in a 36 px
     indigo-50 rounded square, the title (semibold, slate-900, `text-sm`), optional subtitle
     (`text-xs` slate-500), and when `count > 0` a small rose-600 pill with white count text at the
     top right. `accessibilityRole="button"`, label = title (+ count).
   - New `StatTile({ label, value, icon?, tone? })` with `tone: "slate" | "indigo" | "emerald" | "amber" | "rose"`:
     small label (`text-xs` slate-500), big value (`text-lg font-bold`), coloured icon circle.

**Acceptance:** `npx tsc --noEmit -p .` passes; nothing else changed.

---

## M9-11b — Home screen and top chrome for phones

**Edit only:** `src/app/index.tsx`, `src/components/user-switcher.tsx`, `src/components/demo-banner.tsx`.

1. `index.tsx` (keep `fetchDeals`, `pendingActions`, `isAsha`, the verify-email error box and all routes):
   - Header row: `H1` "Deals" with a `Muted` line under it, "Contracts, milestones and escrow in one
     place."; on the right an `IconButton` `refresh` (label "Refresh", uses `refreshing`).
   - If `isAsha`: a full-width primary `Button` `icon="add"` "New deal" under the header.
   - Quick actions: a grid (`flex-row flex-wrap -mx-1.5`, each item `w-1/2 sm:w-1/4 p-1.5`) of four
     `ActionTile`s: Activity (`activity`, subtitle "Needs you and recent", `count={pendingCount}`),
     My summary (`summary`, "Money and milestones"), Profile (`profile`, "Skills and trust"),
     My invites (`invites`, "Rescue work offers").
   - `SectionTitle` "Your deals" with the deal count on the right.
   - Deal cards: left a 40 px rounded-xl square with the `work` icon (indigo-50 / indigo-600); title
     (`numberOfLines={2}`), `Muted` "JP · JPY · 2 milestones"; `Badge` at top right. Bottom row: the
     price (`formatMoney`) bold and the role text with a `people` icon; a `chevron` icon at the far
     right. Same `onPress`.
   - Empty state: `Card` + `EmptyState icon="work" title="No deals yet"` with the same buttons as now.
2. `user-switcher.tsx` (keep every handler, the admin "AI usage" link, demo pills and the invited
   candidate logic): make it compact on phones — one line "Signed in as {name}" with a small round
   avatar (first letter, indigo-100 / indigo-700) and the role as a small `Badge`-like pill; "Log out"
   becomes a small button with the `logout` icon. The demo pills row stays, `flex-wrap`, with smaller
   vertical padding. Total height on a phone should be about 2/3 of today.
3. `demo-banner.tsx`: keep the text "Demo · fake data only"; make the strip thinner (`py-1`) with a
   small `shield` icon before the text.

---

## M9-11c — My invites: explain the empty state and polish for phones

**Edit only:** `src/app/invites.tsx`.

Keep the fetch, accept/decline handlers, `parsePrivateBrief`, `parseRevealed` and every shown fact.

1. Header: `H1` "My invites" + `Muted` "Rescue work offers sent to you as a freelancer." and an
   `IconButton` `refresh` on the right. Remove the "Deals" button (the stack back button already
   goes home).
2. **Empty state** (`invites.length === 0`): `Card` + `EmptyState icon="invites" title="No rescue invites yet"` with:
   - Text: "Rescue invites go to other freelancers that FreelanceGuard matched when a client starts a
     rescue. They are not sent to the client or to the freelancer who went silent."
   - A small "How to see one in the demo" box (slate-50, rounded-xl, numbered list, `text-sm`):
     1. "Log in as Asha (client)."
     2. "Open a deal with a ghosted or overdue milestone and tap Start a rescue."
     3. "Find matches, then Send invites."
     4. "Under Invites sent, tap Demo: open as this freelancer. Their invite shows here."
   - Buttons (wrap on phones): primary `icon="home"` "Go to my deals" → `router.push("/")`, and
     secondary `icon="refresh"` "Refresh".
3. Invite cards: header with a 40 px rose-50 square and the `rescue` icon, "Rescue invite", the status
   `Badge`, and a `clock` icon before "Answer by …". The redaction pill gets the `shield` icon (AI:
   purple; code rules: slate). Budget left and Deadline become two `StatTile`s side by side
   (`wallet` indigo, `clock` amber) that wrap on narrow screens. Milestone rows get a `check` style
   bullet list. Accept (`icon="check"`) and Decline (`icon="close"`) stay full-width side by side.
   The revealed banner and the accepted note get a `verified` icon.

---

## M9-11d — Activity, My summary and Profile: icons and phone layout

**Edit only:** `src/app/activity.tsx`, `src/app/summary.tsx`, `src/app/profile.tsx`, `src/lib/activity.ts`.

1. `activity.tsx`: `SectionTitle` with icons (`warning` for "Needs your action", `history` for
   "Recent activity"); each row gets a leading 32 px coloured circle with an icon chosen from the
   event type (fund/approve/paid → `money` emerald; submit → `send` indigo; ghosted/dispute →
   `warning`/`dispute` rose; contract locked → `lock` indigo; AI events (`submission_checked`,
   `rescue_matched`, `breach_notice_drafted`, `rulebook_check_created`, `assistant_run_started`) →
   `ai` purple; anything else → `history` slate) and a trailing `chevron`. Empty state uses
   `EmptyState icon="check"` "Nothing needs you right now." Refresh becomes an `IconButton`.
2. `summary.tsx`: the four money cards become `StatTile`s in a 2-column grid on phones (4 across on
   wide): Contract value (`work`, slate), Paid (`check`, emerald), In escrow (`lock`, indigo),
   Refunded (`history`, amber). Section titles with `SectionTitle`. Bars keep their logic; make them
   `h-2 rounded-full` on a slate-100 track. Trust card gets the `verified` icon.
3. `profile.tsx`: trust facts as three `StatTile`s (Completed milestones `check` emerald, On time
   `clock` indigo, Deals abandoned `warning` rose) in a wrapping row; form fields stacked full-width
   on phones; inputs `min-h-[44px] rounded-xl`; Save button `icon="check"` full-width on phones.
4. `src/lib/activity.ts`: in `describeEvent`, the actor word for a known user who is neither the
   client nor the freelancer (today "Someone") becomes "An admin". No other change.

## Acceptance checks (supervisor, after each slice)

1. `git diff --stat` (plus new files) shows only the files the slice allows. Nothing under `backend/`.
2. `cd apps/mobile && npx tsc --noEmit -p .` passes.
3. `cd apps/mobile && npx expo export --platform web --output-dir <scratchpad>/fg-web-check` builds
   (delete that folder after).
4. Read the diff: no handler, API call, route or text meaning changed beyond the slice.
   Do not commit. Report the diff summary and the check output.
