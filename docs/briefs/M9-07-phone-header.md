# Brief M9-07 — Header that fits phone screens

- **Milestone:** M9 Frontend polish. Decisions D1, D19.
- **Written by:** Claude (Opus). **Code by:** Antigravity worker `gemini-4-hydrogen-high`, effort high.
- **Why:** on a phone (the Pixel 9 emulator, 412 dp wide) the header title shows "Freel…",
  because the demo-login switcher sits in `headerRight` and takes most of the width. Expo Go's
  floating tools button also covers the last pill.
- **Status:** ready to run

## Design (Opus)

All in `apps/mobile/src/`. NativeWind `className` only. No new packages.

1. **`app/_layout.tsx`:** remove `headerRight`. The header shows only the title "FreelanceGuard"
   (full, never cut). Keep everything else (the routes, `screenLayout`, the banner).
2. **`components/user-switcher.tsx` → a bar under the header.** Render it inside `screenLayout`,
   **above** `DemoBanner`, as a full-width white row with a bottom border:
   - a small label "Demo login" on the left;
   - then the pills in a **horizontal `ScrollView`** (`horizontal`,
     `showsHorizontalScrollIndicator={false}`), so they never squeeze the title, on any width;
   - the pills keep their current look (active filled indigo; the 4th invited-freelancer pill
     amber with its "×");
   - the pill text is shorter on narrow screens: use `useWindowDimensions()`. When width < 500,
     show "Asha", "Kenji", "Admin", "Cand. #n"; otherwise keep "Asha · Client" and so on;
   - add `paddingRight: 72` to the scroll content, so the last pill can scroll out from under
     Expo Go's floating button.
3. **`components/demo-banner.tsx`:** on width < 500, use the shorter text "Demo · fake data
   only". Otherwise keep the current text.
4. The pills must remain tappable, with `accessibilityRole="button"`, and the active one with
   `accessibilityState={{ selected: true }}`.

## Prompt for the worker (send exactly this, with the Why line and the Design section pasted in)

You are editing the FreelanceGuard Expo app (React Native + web) in `apps/mobile/`. You can read
and edit files only. **Use only your file tools. Never try to run a shell command: it will be
denied and your run will stop.** No new npm packages. Strict TypeScript (no `any`), no
`console.log`.

**Read first:** `apps/mobile/AGENTS.md`, `apps/mobile/src/app/_layout.tsx`,
`apps/mobile/src/components/user-switcher.tsx`, `apps/mobile/src/components/demo-banner.tsx`,
`apps/mobile/src/lib/session.tsx`.

[Supervisor: paste the Why line and "Design" here.]

**Edit only these files:** `apps/mobile/src/app/_layout.tsx`,
`apps/mobile/src/components/user-switcher.tsx`, `apps/mobile/src/components/demo-banner.tsx`.
When done, list every file and one line each.

---

## Acceptance checks (supervisor)

`npx tsc --noEmit -p .` and a web export to the scratchpad. Do not touch the running Expo server
(port 8081), the API (port 8000) or the emulator. Claude checks the result on the Pixel 9
emulator and in the browser. Do not commit.
