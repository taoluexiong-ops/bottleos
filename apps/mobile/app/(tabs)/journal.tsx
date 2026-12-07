import { colors } from "@bottleos/design-tokens";
import { ScrollView, StyleSheet, Text, View } from "react-native";

export default function JournalScreen() {
  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.kicker}>DAILY CURATED PRESS</Text>
      <Text style={styles.title}>Fine Wine Journal</Text>
      <Text style={styles.subtitle}>每日精选与权威酒评</Text>
      <View style={styles.card}>
        <Text style={styles.body}>
          每日抓取勃艮第、香槟、波尔多本地新闻以及法国、香港、德国、瑞士等重点市场酒类媒体与权威酒评摘要。
        </Text>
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
