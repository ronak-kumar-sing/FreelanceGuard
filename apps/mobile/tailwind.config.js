const { hairlineWidth } = require('nativewind/theme');
const plugin = require('tailwindcss/plugin');

// Manrope ships one file per weight, so each weight is its own font family. fontWeight alone
// would make Android draw a fake bold, so font-medium / font-semibold / font-bold pick the file.
const fontWeights = plugin(({ addUtilities }) => {
  addUtilities({
    '.font-normal': { fontFamily: 'Manrope_400Regular' },
    '.font-medium': { fontFamily: 'Manrope_500Medium' },
    '.font-semibold': { fontFamily: 'Manrope_600SemiBold' },
    '.font-bold': { fontFamily: 'Manrope_700Bold' },
    '.font-extrabold': { fontFamily: 'Manrope_700Bold' },
  });
});

/** @type {import('tailwindcss').Config} */
module.exports = {
  // Every file that uses NativeWind classes.
  content: ['./src/**/*.{js,jsx,ts,tsx}'],
  presets: [require('nativewind/preset')],
  // 'class' (not 'media'): the web app sets the colour scheme itself; 'media' crashes on web.
  darkMode: 'class',
  corePlugins: { fontWeight: false },
  theme: {
    extend: {
      fontFamily: {
        sans: ['Manrope_400Regular'],
      },
      // React Native Reusables theme tokens. The values are CSS variables in src/tailwind.css,
      // set to FreelanceGuard's brand (navy + brass). Do not use raw slate-*/indigo-* classes.
      colors: {
        border: 'hsl(var(--border))',
        input: 'hsl(var(--input))',
        ring: 'hsl(var(--ring))',
        background: 'hsl(var(--background))',
        foreground: 'hsl(var(--foreground))',
        primary: {
          DEFAULT: 'hsl(var(--primary))',
          foreground: 'hsl(var(--primary-foreground))',
        },
        secondary: {
          DEFAULT: 'hsl(var(--secondary))',
          foreground: 'hsl(var(--secondary-foreground))',
        },
        destructive: {
          DEFAULT: 'hsl(var(--destructive))',
          foreground: 'hsl(var(--destructive-foreground))',
          soft: 'hsl(var(--destructive-soft))',
        },
        success: {
          DEFAULT: 'hsl(var(--success))',
          foreground: 'hsl(var(--success-foreground))',
          soft: 'hsl(var(--success-soft))',
        },
        warning: {
          DEFAULT: 'hsl(var(--warning))',
          foreground: 'hsl(var(--warning-foreground))',
          soft: 'hsl(var(--warning-soft))',
        },
        // Brass marks escrow and locked contracts, nothing else.
        brass: {
          DEFAULT: 'hsl(var(--brass))',
          soft: 'hsl(var(--brass-soft))',
          bright: 'hsl(var(--brass-bright))',
        },
        // Ink is the navy money panel.
        ink: {
          DEFAULT: 'hsl(var(--ink))',
          foreground: 'hsl(var(--ink-foreground))',
          muted: 'hsl(var(--ink-muted))',
          border: 'hsl(var(--ink-border))',
        },
        muted: {
          DEFAULT: 'hsl(var(--muted))',
          foreground: 'hsl(var(--muted-foreground))',
        },
        accent: {
          DEFAULT: 'hsl(var(--accent))',
          foreground: 'hsl(var(--accent-foreground))',
        },
        popover: {
          DEFAULT: 'hsl(var(--popover))',
          foreground: 'hsl(var(--popover-foreground))',
        },
        card: {
          DEFAULT: 'hsl(var(--card))',
          foreground: 'hsl(var(--card-foreground))',
        },
      },
      borderRadius: {
        lg: 'var(--radius)',
        md: 'calc(var(--radius) - 2px)',
        sm: 'calc(var(--radius) - 4px)',
      },
      borderWidth: {
        hairline: hairlineWidth(),
      },
    },
  },
  future: {
    hoverOnlyWhenSupported: true,
  },
  plugins: [require('tailwindcss-animate'), fontWeights],
};
