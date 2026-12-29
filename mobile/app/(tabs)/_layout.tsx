import { useQuery } from "@tanstack/react-query";
import { Tabs } from "expo-router";
import { api } from "@/api";
import { t } from "@/i18n";
import { useCan } from "@/session";
import { Icon, useColors, type IconName } from "@/ui";

export default function TabsLayout() {
  const c = useColors();
  const can = useCan();
  const features = useQuery({ queryKey: ["features"], queryFn: () => api<{ modules: Record<string, boolean> }>("/tenant/features") });
  const lina = can("ai_assistant:read") && features.data?.modules.lina !== false;
  const icon = (name: IconName) => ({ focused }: { focused: boolean }) =>
    <Icon name={focused ? name : (`${name}-outline` as IconName)} tone={focused ? "brand" : "muted"} size={23} />;
  return (
    <Tabs screenOptions={{
      headerStyle: { backgroundColor: c.card }, headerTintColor: c.text, tabBarActiveTintColor: c.brand, tabBarInactiveTintColor: c.muted,
      tabBarStyle: { backgroundColor: c.card, borderTopColor: c.line }, sceneStyle: { backgroundColor: c.bg },
    }}>
      <Tabs.Screen name="index" options={{ title: t("Documents"), tabBarIcon: icon("folder") }} />
      <Tabs.Screen name="tasks" options={{ title: t("Tâches"), tabBarIcon: icon("checkbox") }} />
      <Tabs.Screen name="lina" options={{ title: "Lina", tabBarIcon: icon("sparkles"), href: lina ? undefined : null }} />
      <Tabs.Screen name="account" options={{ title: t("Compte"), tabBarIcon: icon("person-circle") }} />
    </Tabs>
  );
}
