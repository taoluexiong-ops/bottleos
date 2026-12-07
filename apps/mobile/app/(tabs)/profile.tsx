import { colors } from "@bottleos/design-tokens";
import { ScrollView, StyleSheet, Text, View } from "react-native";

export default function ProfileScreen() {
  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.kicker}>ACCOUNT & PREFERENCES</Text>
      <Text style={styles.title}>Profile · 个人设置</Text>
      <View style={styles.card}>
        <Text style={styles.rowTitle}>Stage 1 Private Alpha</Text>
        <Text style={styles.rowSub}>默认国家、货币偏好、额度管理与个人档案导出</Text>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bgCanvas },
  content: { padding: 20, gap: 12 },
  kicker: { fontSize: 11, letterSpacing: 1, color: colors.textSecondary },
  title: { fontSize: 28, fontWeight: "500", color: colors.textPrimary },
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
