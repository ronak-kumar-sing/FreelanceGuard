/** @type {import('tailwindcss').Config} */
module.exports = {
  // Every file that uses NativeWind classes.
  content: ['./src/**/*.{js,jsx,ts,tsx}'],
  presets: [require('nativewind/preset')],
  // 'class' (not 'media'): the web app sets the colour scheme itself; 'media' crashes on web.
  darkMode: 'class',
  theme: {
    extend: {},
  },
  plugins: [],
};
