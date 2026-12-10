import React, { useEffect, useState } from "react";
import { BackHandler, StatusBar, View } from "react-native";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";
import { ThemeProvider, useTheme } from "./src/context/ThemeContext";
import { CabinetProvider, useCabinet } from "./src/context/CabinetContext";
import AuthScreen from "./src/screens/AuthScreen";
import DashboardScreen from "./src/screens/DashboardScreen";
import SettingsScreen from "./src/screens/SettingsScreen";
import { Button, Txt } from "./src/components/ui";
function Root() {
  const { user, toast, dismissToast } = useCabinet();
  const { theme, mode } = useTheme();
  const [settings, setSettings] = useState(false);
  useEffect(() => {
    if (!user) setSettings(false);
  }, [user]);
  useEffect(() => {
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      if (!settings) return false;
      setSettings(false);
      return true;
    });
    return () => sub.remove();
  }, [settings]);
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: theme.background }}>
      <StatusBar
        barStyle={mode === "dark" ? "light-content" : "dark-content"}
      />
      {!user ? (
        <AuthScreen />
      ) : settings ? (
        <SettingsScreen onBack={() => setSettings(false)} />
      ) : (
        <DashboardScreen onSettings={() => setSettings(true)} />
      )}
      {!!toast && (
        <View
          style={{
            padding: 16,
            backgroundColor: theme.card,
            borderTopWidth: 2,
            borderColor: "#F59E0B",
          }}
        >
          <Txt accessibilityRole="alert">{toast}</Txt>
          <Button
            secondary
            label="Закрыть уведомление"
            onPress={dismissToast}
          />
        </View>
      )}
    </SafeAreaView>
  );
}
export default function App() {
  return (
    <SafeAreaProvider>
      <ThemeProvider>
        <CabinetProvider>
          <Root />
        </CabinetProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}
