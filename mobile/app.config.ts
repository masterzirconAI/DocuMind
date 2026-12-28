import type { ExpoConfig } from "expo/config";

/**
 * Doctasens AI, mobile app. EAS_PROJECT_ID and EXPO_OWNER come from the ZirconAI Expo account (`eas init`, see README.md):
 * push alerts need them, everything else works without.
 */
const projectId = process.env.EAS_PROJECT_ID;

const config: ExpoConfig = {
  name: "Doctasens AI",
  slug: "doctasens-ai",
  owner: process.env.EXPO_OWNER,
  version: "1.0.0",
  scheme: "doctasens",
  orientation: "default",
  userInterfaceStyle: "automatic",
  icon: "./assets/icon.png",
  primaryColor: "#4f46e5",
  ios: {
    bundleIdentifier: "fr.zirconai.doctasens",
    supportsTablet: true,
    config: { usesNonExemptEncryption: false }, // HTTPS and the system's own secure storage only
    infoPlist: { CFBundleDevelopmentRegion: "fr", CFBundleLocalizations: ["fr", "en"] },
    privacyManifests: {
      NSPrivacyTracking: false,
      NSPrivacyCollectedDataTypes: [
        "NSPrivacyCollectedDataTypeEmailAddress", "NSPrivacyCollectedDataTypeName", "NSPrivacyCollectedDataTypeDeviceID",
        "NSPrivacyCollectedDataTypePhotosorVideos", "NSPrivacyCollectedDataTypeOtherUserContent",
      ].map((type) => ({
        NSPrivacyCollectedDataType: type, NSPrivacyCollectedDataTypeLinked: true, NSPrivacyCollectedDataTypeTracking: false,
        NSPrivacyCollectedDataTypePurposes: ["NSPrivacyCollectedDataTypePurposeAppFunctionality"],
      })),
    },
  },
  android: {
    package: "fr.zirconai.doctasens",
    adaptiveIcon: { foregroundImage: "./assets/adaptive-foreground.png", backgroundColor: "#4f46e5" },
    allowBackup: false, // the phone's secret must not leave with a cloud backup
    blockedPermissions: ["android.permission.RECORD_AUDIO", "android.permission.SYSTEM_ALERT_WINDOW"],
    // Firebase settings for push alerts, stored as an EAS file variable (never in Git).
    ...(process.env.GOOGLE_SERVICES_JSON ? { googleServicesFile: process.env.GOOGLE_SERVICES_JSON } : {}),
  },
  web: { bundler: "metro", output: "single", favicon: "./assets/icon.png" }, // development and tests only
  plugins: [
    "expo-router",
    ["expo-splash-screen", { image: "./assets/splash.png", imageWidth: 160, backgroundColor: "#f8fafc", dark: { image: "./assets/splash.png", backgroundColor: "#0b1020" } }],
    ["expo-secure-store", { configureAndroidBackup: false, faceIDPermission: "Doctasens AI utilise Face ID pour protéger vos documents et valider vos connexions." }],
    ["expo-local-authentication", { faceIDPermission: "Doctasens AI utilise Face ID pour protéger vos documents et valider vos connexions." }],
    ["expo-image-picker", {
      photosPermission: "Doctasens AI accède aux photos que vous choisissez de déposer dans vos documents.",
      cameraPermission: "Doctasens AI utilise l'appareil photo pour photographier un document à déposer.",
      microphonePermission: false,
    }],
    ["expo-notifications", { icon: "./assets/notification.png", color: "#4f46e5" }],
    "expo-localization", "expo-font", "expo-web-browser", "expo-sharing", "expo-document-picker", "expo-status-bar",
  ],
  extra: {
    // The site's address: Google / Microsoft sign-in must start on the host that receives the provider's answer.
    apiUrl: process.env.EXPO_PUBLIC_API_URL ?? "https://doctasensai.zirconai.fr/api/v1",
    // Files go straight to the API: the site's host caps request bodies at about 4.5 MB.
    uploadUrl: process.env.EXPO_PUBLIC_UPLOAD_URL ?? process.env.EXPO_PUBLIC_API_URL ?? "https://api.doctasensai.zirconai.fr/api/v1",
    ...(projectId ? { eas: { projectId } } : {}),
  },
  experiments: { typedRoutes: false },
};

export default config;
