import { Stack } from "expo-router";
import { View, ActivityIndicator } from "react-native";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";
import { StatusBar } from "expo-status-bar";
import { useFonts, Figtree_400Regular, Figtree_600SemiBold, Figtree_700Bold } from "@expo-google-fonts/figtree";
import { C } from "@/theme";

export default function RootLayout() {
  const [loaded] = useFonts({ Figtree_400Regular, Figtree_600SemiBold, Figtree_700Bold });
  return (
    <SafeAreaProvider>
      <StatusBar style="dark" />
      <SafeAreaView style={{ flex: 1, backgroundColor: C.bg }}>
        {/* each screen sets its own width: a phone column, or two columns on wide screens */}
        <View style={{ flex: 1, width: "100%" }}>
          {loaded ? (
            <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: C.bg }, animation: "slide_from_right" }} />
          ) : (
            <View style={{ flex: 1, alignItems: "center", justifyContent: "center" }}><ActivityIndicator color={C.blue} /></View>
          )}
        </View>
      </SafeAreaView>
    </SafeAreaProvider>
  );
}
