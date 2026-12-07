import { colors } from "@bottleos/design-tokens";
import { ScrollView, StyleSheet, Text, View } from "react-native";

export default function ArchiveScreen() {
  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.kicker}>PERSONAL TASTING CELLAR</Text>
      <Text style={styles.title}>Private Wine Archive</Text>
      <Text style={styles.subtitle}>个人酒簿与品饮档案</Text>
      <View style={styles.card}>
        <Text style={styles.body}>拍酒标或从核查页一键收录，自动沉淀当日市价与生物动力日。</Text>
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
  },
  body: { fontSize: 14, color: colors.textSecondary, lineHeight: 22 },
});
