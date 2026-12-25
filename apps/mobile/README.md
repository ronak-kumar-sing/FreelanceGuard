# FreelanceGuard app

The web, Android and iOS screens of FreelanceGuard, built with Expo SDK 58 (React Native),
Expo Router, NativeWind and TypeScript. Only the web build has been tested.

## Run

Start the API first (see the [main README](../../README.md)). Then:

```bash
npm ci
NODE_OPTIONS=--max-old-space-size=6144 npx expo start --web --port 8081
```

## Settings

Both are optional. Without them the app calls the API on port 8000 of the same host.

| Variable | Example | Used by |
| --- | --- | --- |
| `EXPO_PUBLIC_WEB_API_URL` | `https://your-api.example.com` | Web build |
| `EXPO_PUBLIC_API_URL` | `http://192.168.1.10:8000` | Android and iOS |

## Check

```bash
npx tsc --noEmit -p .
npx expo export --platform web
```

## Folders

- `src/app/`: screens (file-based routes)
- `src/components/`: shared parts of screens
- `src/lib/`: API client, session, types and formatting
