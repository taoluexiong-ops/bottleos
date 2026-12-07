import { colors } from "@bottleos/design-tokens";
import { ScrollView, StyleSheet, Text, View } from "react-native";

export default function JournalScreen() {
  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.kicker}>DAILY CURATED PRESS · 本地产区 · 法国 · HK / DE / CH</Text>
      <Text style={styles.title}>Journal · 酒界精选</Text>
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
  content: { padding: 20, gap: 12 },
  kicker: { fontSize: 11, letterSpacing: 1, color: colors.textSecondary },
  title: { fontSize: 28, fontWeight: "500", color: colors.textPrimary },
  card: {
    backgroundColor: colors.bgSurface,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.borderHairline,
    padding: 20,
  },
  body: { fontSize: 14, color: colors.textSecondary, lineHeight: 22 },
});
