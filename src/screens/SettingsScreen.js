import React from "react";
import { ScrollView, View } from "react-native";
import { Button, Card, Muted, Title, Txt } from "../components/ui";
import ActivityFeed from "../components/ActivityFeed";
import { useCabinet } from "../context/CabinetContext";
import { useTheme } from "../context/ThemeContext";
export default function SettingsScreen({ onBack }) {
  const { user, myEvents, logout } = useCabinet();
  const { mode, toggle } = useTheme();
  return (
    <ScrollView contentContainerStyle={{ padding: 20 }}>
      <View
        style={{ width: "100%", maxWidth: 700, alignSelf: "center", gap: 20 }}
      >
        <Button secondary label="Назад к ключам" onPress={onBack} />
        <Title>Профиль и настройки</Title>
        <Card style={{ gap: 10 }}>
          <Txt>{user.full_name}</Txt>
          <Muted>@{user.username}</Muted>
          <Muted>{user.role === "admin" ? "Администратор" : "Сотрудник"}</Muted>
        </Card>
        <Button
          secondary
          label={
            mode === "dark" ? "Включить светлую тему" : "Включить тёмную тему"
          }
          onPress={toggle}
        />
        <Title>Моя история</Title>
        <Muted>Последние 50 операций вашего аккаунта.</Muted>
        <ActivityFeed events={myEvents} />
        <Button label="Выйти из аккаунта" onPress={logout} />
      </View>
    </ScrollView>
  );
}
