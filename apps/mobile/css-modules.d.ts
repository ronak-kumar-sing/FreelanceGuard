// Lets TypeScript accept CSS imports (the NativeWind stylesheet) even where the
// Expo-generated expo-env.d.ts does not exist yet, e.g. in a fresh CI checkout.
declare module "*.css";
