/** @type {import('tailwindcss').Config} */
module.exports = {
  // Every file that uses NativeWind classes.
  content: ['./src/**/*.{js,jsx,ts,tsx}'],
  presets: [require('nativewind/preset')],
  theme: {
    extend: {},
  },
  plugins: [],
};
