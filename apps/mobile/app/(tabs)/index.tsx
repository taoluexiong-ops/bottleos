import { colors } from "@bottleos/design-tokens";
import { ScrollView, StyleSheet, Text, TextInput, View } from "react-native";

export default function DiscoverScreen() {
  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <View style={styles.topStrip}>
        <Text style={styles.stripText}>CN · 中国内地 (CNY)</Text>
        <Text style={styles.stripText}>果日 · 至 21:30</Text>
      </View>

      <Text style={styles.kicker}>BURGUNDY · BORDEAUX · CHAMPAGNE</Text>
      <Text style={styles.title}>Wine Menu Copilot</Text>
      <Text style={styles.subtitle}>酒单核查与选酒决策</Text>

      <View style={styles.card}>
        <TextInput
          multiline
          numberOfLines={3}
          placeholder="输入酒名（如 Krug 171）或粘贴酒单..."
          placeholderTextColor={colors.textSecondary}
          style={styles.input}
        />
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bgCanvas },
  content: { padding: 20, gap: 16 },
  topStrip: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: 10,
    backgroundColor: colors.bgElevated,
    borderWidth: 1,
    borderColor: colors.borderHairline,
  },
  stripText: { fontSize: 13, color: colors.textPrimary },
  kicker: { fontSize: 11, letterSpacing: 1, color: colors.textSecondary },
  title: { fontSize: 28, fontWeight: "500", color: colors.textPrimary },
  subtitle: { fontSize: 22, fontWeight: "400", color: colors.textPrimary, marginTop: -8 },
  card: {
    backgroundColor: colors.bgSurface,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.borderHairline,
    padding: 16,
  },
  input: {
    minHeight: 84,
    backgroundColor: colors.bgElevated,
    borderRadius: 10,
    padding: 12,
    fontSize: 14,
    color: colors.textPrimary,
    textAlignVertical: "top",
  },
});
