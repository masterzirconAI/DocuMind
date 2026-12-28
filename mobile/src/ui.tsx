import { Ionicons } from "@expo/vector-icons";
import type { ComponentProps, ReactNode } from "react";
import {
  ActivityIndicator, Pressable, StyleSheet, Text as RNText, TextInput, useColorScheme, View,
  type StyleProp, type TextInputProps, type TextProps, type TextStyle, type ViewStyle,
} from "react-native";

const light = {
  bg: "#f8fafc", card: "#ffffff", text: "#0f172a", muted: "#5b6780", line: "#e2e8f0", brand: "#4f46e5", brandSoft: "#eef2ff",
  onBrand: "#ffffff", ok: "#047857", okSoft: "#ecfdf5", bad: "#be123c", badSoft: "#fff1f2", warn: "#b45309", warnSoft: "#fffbeb",
};
const dark: typeof light = {
  bg: "#0b1020", card: "#141a2e", text: "#f1f5f9", muted: "#9aa7bf", line: "#263049", brand: "#6366f1", brandSoft: "#1e2447",
  onBrand: "#ffffff", ok: "#34d399", okSoft: "#0c2a24", bad: "#fb7185", badSoft: "#331522", warn: "#fbbf24", warnSoft: "#2e2412",
};
export type Colors = typeof light;
export const useColors = (): Colors => (useColorScheme() === "dark" ? dark : light);
export type IconName = ComponentProps<typeof Ionicons>["name"];

const VARIANTS = {
  title: { fontSize: 26, lineHeight: 32, fontWeight: "700" },
  heading: { fontSize: 17, lineHeight: 23, fontWeight: "600" },
  body: { fontSize: 15, lineHeight: 21 },
  small: { fontSize: 13, lineHeight: 18 },
} satisfies Record<string, TextStyle>;

export function Text({ variant = "body", tone = "text", style, ...props }: TextProps & { variant?: keyof typeof VARIANTS; tone?: keyof Colors }) {
  const c = useColors();
  return <RNText {...props} style={[VARIANTS[variant], { color: c[tone] }, style]} />;
}

export function Icon({ name, size = 20, tone = "muted" }: { name: IconName; size?: number; tone?: keyof Colors }) {
  return <Ionicons name={name} size={size} color={useColors()[tone]} />;
}

export function Card({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const c = useColors();
  return <View style={[s.card, { backgroundColor: c.card, borderColor: c.line }, style]}>{children}</View>;
}

export function Button({ label, onPress, kind = "primary", icon, loading, disabled, style, testID }: {
  label: string; onPress: () => void; kind?: "primary" | "secondary" | "danger"; icon?: IconName; loading?: boolean; disabled?: boolean;
  style?: StyleProp<ViewStyle>; testID?: string;
}) {
  const c = useColors();
  const fg = kind === "primary" ? c.onBrand : kind === "danger" ? c.bad : c.text;
  return (
    <Pressable testID={testID} accessibilityRole="button" accessibilityState={{ disabled: !!(disabled || loading), busy: !!loading }}
               disabled={disabled || loading} onPress={onPress}
               style={({ pressed }) => [s.button, kind === "primary" ? { backgroundColor: c.brand } : { backgroundColor: c.card, borderWidth: 1, borderColor: c.line },
                                        (disabled || pressed) && { opacity: 0.6 }, style]}>
      {loading ? <ActivityIndicator color={fg} /> : <>
        {icon && <Ionicons name={icon} size={18} color={fg} />}
        <RNText style={[VARIANTS.body, { color: fg, fontWeight: "600" }]}>{label}</RNText>
      </>}
    </Pressable>
  );
}

export function Field({ label, ...props }: TextInputProps & { label: string }) {
  const c = useColors();
  return (
    <View style={{ gap: 6 }}>
      <Text variant="small" style={{ fontWeight: "600" }}>{label}</Text>
      <TextInput accessibilityLabel={label} placeholderTextColor={c.muted} {...props}
                 style={[s.input, { color: c.text, backgroundColor: c.card, borderColor: c.line }, props.style]} />
    </View>
  );
}

export function Notice({ tone, icon, children }: { tone: "bad" | "warn" | "ok"; icon: IconName; children: ReactNode }) {
  const c = useColors();
  return (
    <View accessibilityRole="alert" style={[s.notice, { backgroundColor: c[`${tone}Soft`] }]}>
      <Icon name={icon} tone={tone} size={18} />
      <Text variant="small" tone={tone} style={{ flex: 1 }}>{children}</Text>
    </View>
  );
}

export function Row({ icon, title, detail, right, onPress, testID }: {
  icon?: IconName; title: string; detail?: string | null; right?: ReactNode; onPress?: () => void; testID?: string;
}) {
  const c = useColors();
  return (
    <Pressable testID={testID} disabled={!onPress} accessibilityRole={onPress ? "button" : undefined} onPress={onPress}
               style={({ pressed }) => [s.row, pressed && { backgroundColor: c.brandSoft }]}>
      {icon && <View style={[s.rowIcon, { backgroundColor: c.brandSoft }]}><Icon name={icon} tone="brand" /></View>}
      <View style={{ flex: 1, gap: 2 }}>
        <Text numberOfLines={2} style={{ fontWeight: "600" }}>{title}</Text>
        {!!detail && <Text variant="small" tone="muted" numberOfLines={2}>{detail}</Text>}
      </View>
      {right ?? (onPress && <Icon name="chevron-forward" size={18} />)}
    </Pressable>
  );
}

export const Line = () => <View style={{ height: StyleSheet.hairlineWidth, backgroundColor: useColors().line }} />;

export function Empty({ icon, title, detail }: { icon: IconName; title: string; detail?: string }) {
  return (
    <View style={s.empty}>
      <Icon name={icon} size={36} />
      <Text variant="heading" style={{ textAlign: "center" }}>{title}</Text>
      {detail && <Text tone="muted" style={{ textAlign: "center" }}>{detail}</Text>}
    </View>
  );
}

export const Loading = () => <View style={s.empty}><ActivityIndicator color={useColors().brand} /></View>;

const s = StyleSheet.create({
  card: { borderRadius: 16, borderWidth: 1, overflow: "hidden" },
  button: { minHeight: 48, borderRadius: 12, paddingHorizontal: 16, paddingVertical: 12, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8 },
  input: { minHeight: 48, borderRadius: 12, borderWidth: 1, paddingHorizontal: 14, fontSize: 16 },
  notice: { flexDirection: "row", gap: 8, borderRadius: 12, padding: 12, alignItems: "flex-start" },
  row: { flexDirection: "row", alignItems: "center", gap: 12, padding: 14, minHeight: 60 },
  rowIcon: { width: 38, height: 38, borderRadius: 10, alignItems: "center", justifyContent: "center" },
  empty: { padding: 32, gap: 10, alignItems: "center", justifyContent: "center", flexGrow: 1 },
});
