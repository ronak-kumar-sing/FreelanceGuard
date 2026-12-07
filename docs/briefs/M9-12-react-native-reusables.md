# Briefs M9-12a–c — React Native Reusables (shadcn/ui for React Native) on Tailwind CSS

- **Milestone:** M9 follow-up (Phase 3 product). Frontend only.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Order:** a → b → c, one slice per run, each checked before the next.
- **Decision from Jyoti (2026-12-07):** "install the frontend skill and library, use Tailwind CSS, using
  Antigravity". Library chosen by Jyoti: **React Native Reusables** (github.com/founded-labs/react-native-reusables,
  MIT, the shadcn/ui pattern for React Native on NativeWind).

## Already done by Claude (install, not app code)

- **Tailwind CSS 3.4 + NativeWind 4.2.7** were already the styling system.
- **Packages** (`npx expo install`, all MIT, pure JavaScript, no native code):
  `class-variance-authority`, `clsx`, `tailwind-merge@^2.6.0` (the line for Tailwind 3; 3.x is for
  Tailwind 4), `tailwindcss-animate`, `@rn-primitives/{slot,avatar,label,progress,separator,switch}`.
  Not added: icons (`lucide-react-native`, `react-native-svg`) and portals. We keep `expo-symbols`.
- **Theme:** CSS variables in `src/tailwind.css` (FreelanceGuard brand: indigo primary, slate text and
  borders, plus `success` and `warning`), mapped in `tailwind.config.js` to classes such as `bg-primary`,
  `text-muted-foreground`, `border-border`, `bg-card`, `bg-accent`, `text-destructive`, `bg-success`.
  `tailwindcss-animate` plugin; `metro.config.js` gets `inlineRem: 16` (library requirement: 1rem =
  16 px on Android too, as on the web).
- **Library parts** copied unchanged from the official registry (`packages/registry/src/nativewind`) to
  `src/components/reusables/`: `text, button, card, badge, input, textarea, label, separator, avatar,
  progress, switch, skeleton`. Only the import paths were changed (`@/components/reusables/…`,
  `@/lib/utils`). `src/lib/utils.ts` has `cn()` = `clsx` + `tailwind-merge`.
- **Skill:** `.agents/skills/styling-nativewind-v4-expo` (tristanmanchester/agent-skills, reviewed).

## Rules for every slice (paste into every worker prompt)

You are editing FreelanceGuard's Expo app in `apps/mobile/` (Expo SDK 58, Expo Router, TypeScript
strict, NativeWind 4 + Tailwind CSS 3). Read `.agents/rules/freelanceguard-frontend.md`,
`.agents/skills/styling-nativewind-v4-expo/SKILL.md` (and its `references/patterns.md`) and
`.agents/skills/expo-design-system/SKILL.md` first. Then read every file in
`apps/mobile/src/components/reusables/` and `apps/mobile/src/lib/utils.ts` so you use their real props.
You can read and edit files only. **Use only your file tools. Never try to run a shell command: it will
be denied and your run will stop.**

- Edit only the files the slice names. **Never edit `src/components/reusables/*`** (library code, kept
  as published), `backend/`, `package.json`, lock files, `tailwind.config.js`, `metro.config.js`,
  `src/tailwind.css` or other config. No new npm packages.
- Import library parts with the `@/` alias, for example
  `import { Button as UIButton } from "@/components/reusables/button";` and `import { cn } from "@/lib/utils";`.
- Merge class names with `cn(...)`, never with template strings, so a caller's `className` wins.
- Use the theme classes (`bg-primary`, `text-primary-foreground`, `bg-card`, `border-border`,
  `text-foreground`, `text-muted-foreground`, `bg-muted`, `bg-accent`, `text-accent-foreground`,
  `bg-destructive`, `text-destructive`, `bg-success`, `text-success`, `bg-warning`, `text-warning`,
  `ring-ring`, `rounded-lg`) instead of raw `indigo-600`/`slate-*` for brand, text, borders and surfaces.
  Status colours inside `Badge` (emerald/amber/rose/indigo tints) may stay as they are.
- Text that sits inside a library `Button`, `Badge` or `Card` must be the library `Text` (from
  `@/components/reusables/text`), because those parts pass their text colour through `TextClassContext`.
- **Visual and layout changes only.** Keep every API call, state variable, handler, route, condition,
  `accessibilityLabel` and piece of text meaning the same. Keep all existing exports of
  `src/components/ui.tsx` with the same props (you may add optional props).
- Phone first: no horizontal overflow at 360 px. Tap targets at least 44 px high.
- Icons only through `Icon` from `src/components/icon.tsx`. No emoji.
- When done, list every file you changed with one line each.

---

## M9-12a — Shared UI parts on top of the library

**Edit only:** `src/components/ui.tsx`.

Rebuild the existing exports on the library parts. Same names, same props, same behaviour:

- `Screen`: `bg-background`; keep the ScrollView, padding and `max-w-[960px]`.
- `Card`: use the library `Card`. Override its default spacing with `cn("gap-0 py-0 p-4 sm:p-5 rounded-2xl", className)`
  because our screens put content directly inside. When `onPress` is set, wrap it in a `Pressable`
  (`active:opacity-90`) so the pressed feedback stays; the visual box is the library `Card`.
- `H1`: library `Text` with `className={cn("text-2xl font-bold text-foreground", className)}` and
  `role="heading"`. `H2`: `text-lg font-semibold text-foreground`. `Muted`: library `Text` with
  `variant="muted"`. Do not use the library `h1`/`h2` variants (they add centring and a bottom border).
- `Badge`: use the library `Badge` (`variant="outline"`) and keep today's status → colour mapping and
  `label`/`capitalize` behaviour, applied with `cn`. Its text is the library `Text`.
- `Button`: use the library `Button`. Map `variant`: `primary` → `default`, `secondary` → `outline`,
  `danger` → `destructive`. Map `size`: `md` → `cn("h-11 px-4 rounded-xl")`, `sm` → `cn("h-9 px-3 rounded-lg")`.
  Keep `title`/`children`, `icon` (left of the label, colour white on default/destructive,
  `#475569` on outline, `#94a3b8` when disabled), `loading` (an `ActivityIndicator` instead of the
  label), `disabled`, `className`, `onPress`, `accessibilityRole`, `accessibilityLabel`,
  `accessibilityState`. The label is the library `Text`.
- `ErrorBox`: `bg-destructive/10 border border-destructive/30 rounded-xl p-4`, message `text-destructive`.
- `Loading`: keep the spinner (colour `#4f46e5`) and message (`text-muted-foreground`).
- `IconButton`: library `Button` `variant="outline"` `size="icon"` with `h-11 w-11 rounded-full`.
- `EmptyState`, `SectionTitle`, `ActionTile`, `StatTile`: same layout as now, but with theme classes
  (`bg-card`, `border-border`, `bg-accent`, `text-foreground`, `text-muted-foreground`, `bg-destructive`
  for the count pill) and the library `Text`. `ActionTile` and pressable rows keep `active:` feedback.
- Also re-export the library parts that screens will use, so screens import one place:
  `export { Input } from "@/components/reusables/input";` and the same for `Textarea`, `Label`,
  `Separator`, `Switch`, `Progress`, `Skeleton`, `Avatar`, `AvatarFallback`, and `Text as UIText`.

**Acceptance:** tsc passes; every screen still compiles without changes (same exports and props).

---

## M9-12b — Library parts in the top bar, home, invites and My summary

**Edit only:** `src/components/user-switcher.tsx`, `src/app/index.tsx`, `src/app/invites.tsx`, `src/app/summary.tsx`.

1. `user-switcher.tsx`: the round initial becomes `Avatar` + `AvatarFallback` (size `size-7`,
   `bg-accent`, initial in `text-accent-foreground text-xs font-semibold`), with `alt` = the user name.
   Show the short name: use `shortDemoName(user.name, user.roleLabel)` from `src/lib/demo-users.ts`
   so "Kenji Freelancer" shows as "Kenji" (the role pill already says "Freelancer"). Theme classes
   for the bar (`bg-card`, `border-border`). Keep all handlers and logic.
2. `index.tsx`: deal cards use `Separator` (from `ui.tsx`) instead of the `border-t` line; theme classes.
   While the first load runs (`loading && !deals`), show 3 `Skeleton` blocks (`h-24 w-full rounded-2xl`)
   instead of the spinner. Keep everything else.
3. `invites.tsx`: use `Separator` between the card sections instead of `border-t`/`border-b` lines;
   theme classes. Keep all text and logic.
4. `summary.tsx`: every horizontal bar becomes the library `Progress` with `value` = the same percentage
   as today (0–100) and an `indicatorClassName` that keeps today's colour (for example
   `bg-primary` for locked, `bg-success` for completed or paid, `bg-warning` for waiting,
   `bg-destructive` for disputed/ghosted). Theme classes elsewhere.

---

## M9-12c — Library form fields on Profile, Log in and Create account

**Edit only:** `src/app/profile.tsx`, `src/app/login.tsx`, `src/app/signup.tsx`.

- Every `TextInput` becomes the library `Input` (multi-line bio: `Textarea`), keeping `value`,
  `onChangeText`, `placeholder`, `keyboardType`, `autoCapitalize`, `secureTextEntry`, `autoComplete`,
  `editable`, `onSubmitEditing` and any other prop it has today. Use `className={cn("h-11 rounded-xl", …)}`.
  Field errors: add `aria-invalid` and `border-destructive` when the field has an error.
- Every field label becomes the library `Label` (`nativeID` on the label, `aria-labelledby` on the input).
- `profile.tsx`: "Open to rescue invites" becomes a row with a `Label` and the library `Switch`
  (`checked` = the current value, `onCheckedChange` = the same setter used today). Keep the Yes/No meaning.
- Theme classes; keep all validation, messages, handlers and routes.

## Acceptance checks (supervisor, after each slice)

1. Only the files the slice allows changed (compare against the snapshot). Nothing in
   `src/components/reusables/`, `backend/`, config or package files.
2. `cd apps/mobile && npx tsc --noEmit -p .` passes.
3. `cd apps/mobile && npx expo export --platform web --output-dir <scratchpad>/fg-web-check` builds
   (delete the folder after).
4. Read the diff: no handler, API call, route, condition or text meaning changed beyond the slice.
   Do not commit.
