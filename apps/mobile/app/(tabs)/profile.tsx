import { colors } from "@bottleos/design-tokens";
import { ScrollView, StyleSheet, Text, View } from "react-native";

export default function ProfileScreen() {
  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.kicker}>ACCOUNT &amp; PREFERENCES</Text>
      <Text style={styles.title}>Member Profile</Text>
      <Text style={styles.subtitle}>账户偏好与数据管理</Text>
      <View style={styles.card}>
        <Text style={styles.rowTitle}>Stage 1 Private Alpha</Text>
        <Text style={styles.rowSub}>默认市场、货币偏好、额度管理与个人酒簿导出</Text>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bgCanvas },
  content: { padding: 20, gap: 10 },
  kicker: { fontSize: 11, letterSpacing: 1, color: colors.textSecondary },
  title: { fontSize: 28, fontWeight: "500", color: colors.textPrimary },
  subtitle: { fontSize: 22, fontWeight: "400", color: colors.textPrimary, marginBottom: 6 },
  card: {
    backgroundColor: colors.bgSurface,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.borderHairline,
    padding: 20,
    gap: 4,
  },
  rowTitle: { fontSize: 15, fontWeight: "500", color: colors.textPrimary },
  rowSub: { fontSize: 13, color: colors.textSecondary },
});
