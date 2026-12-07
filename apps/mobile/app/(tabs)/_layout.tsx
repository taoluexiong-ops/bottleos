import { colors } from "@bottleos/design-tokens";
import { Tabs } from "expo-router";

export default function TabLayout() {
  return (
    <Tabs
      screenOptions={{
        headerStyle: { backgroundColor: colors.bgCanvas },
        headerTitleStyle: { color: colors.textPrimary, fontWeight: "500" },
        headerShadowVisible: false,
        tabBarStyle: {
          backgroundColor: colors.bgCanvas,
          borderTopColor: colors.borderHairline,
        },
        tabBarActiveTintColor: colors.accentBurgundy,
        tabBarInactiveTintColor: colors.textSecondary,
      }}
    >
      <Tabs.Screen name="index" options={{ title: "核查", headerTitle: "BottleOS" }} />
      <Tabs.Screen name="journal" options={{ title: "精选", headerTitle: "Journal" }} />
      <Tabs.Screen name="archive" options={{ title: "酒簿", headerTitle: "Archive" }} />
      <Tabs.Screen name="profile" options={{ title: "我的", headerTitle: "Profile" }} />
    </Tabs>
  );
}
