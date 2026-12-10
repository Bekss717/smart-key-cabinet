import React, { useState } from "react";
import { ScrollView, View, useWindowDimensions } from "react-native";
import {
  Brand,
  Button,
  IconButton,
  Muted,
  Row,
  Title,
  Txt,
} from "../components/ui";
import KeyCard, { statuses } from "../components/KeyCard";
import ActivityFeed from "../components/ActivityFeed";
import { useCabinet } from "../context/CabinetContext";
import { useTheme } from "../context/ThemeContext";
export default function DashboardScreen({ onSettings }) {
  const { user, slots, events, error, hardware, serverOffset } = useCabinet();
  const { mode, toggle } = useTheme();
  const { width, fontScale } = useWindowDimensions();
  const [gridWidth, setGridWidth] = useState(0);
  const [tab, setTab] = useState("keys");
  const columns = Math.max(
    1,
    Math.min(
      4,
      Math.floor((gridWidth + 12) / (190 * Math.max(1, fontScale) + 12)),
    ),
  );
  const cardWidth = gridWidth
    ? (gridWidth - 12 * (columns - 1)) / columns
    : "100%";
  return (
    <ScrollView contentContainerStyle={{ padding: width < 380 ? 16 : 24 }}>
      <View
        style={{ width: "100%", maxWidth: 1100, alignSelf: "center", gap: 22 }}
      >
        <Row style={{ flexWrap: "wrap" }}>
          <View style={{ flex: 1, minWidth: 140 }}>
            <Brand />
          </View>
          <IconButton
            name={mode === "dark" ? "sun" : "moon"}
            label="Переключить тему"
            onPress={toggle}
          />
          <IconButton
            name="settings"
            label="Настройки и профиль"
            onPress={onSettings}
          />
        </Row>
        <Title>Здравствуйте, {user.full_name}</Title>
        <Muted>
          Доступно: {slots.filter((slot) => slot.status === "RED").length} ·
          Всего ячеек: {slots.length}
        </Muted>
        {hardware?.mode === "mock" && (
          <Muted>
            Режим симуляции оборудования. Датчики управляются через API
            администратора.
          </Muted>
        )}
        {!!error && (
          <Txt accessibilityRole="alert" style={{ color: "#EF4444" }}>
            {error}
          </Txt>
        )}
        <Row style={{ flexWrap: "wrap" }}>
          {[
            ["keys", "Панель ключей"],
            ["activity", "Журнал событий"],
          ].map(([value, label]) => (
            <View key={value} style={{ flexGrow: 1 }}>
              <Button
                accessibilityRole="tab"
                accessibilityState={{ selected: tab === value }}
                secondary={tab !== value}
                label={label}
                onPress={() => setTab(value)}
              />
            </View>
          ))}
        </Row>
        {tab === "keys" ? (
          <>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 12 }}>
              {Object.entries(statuses).map(([key, [color, label]]) => (
                <Row key={key}>
                  <View
                    style={{
                      width: 10,
                      height: 10,
                      borderRadius: 5,
                      backgroundColor: color,
                    }}
                  />
                  <Muted>{label}</Muted>
                </Row>
              ))}
            </View>
            <View
              onLayout={(event) => setGridWidth(event.nativeEvent.layout.width)}
              style={{ flexDirection: "row", flexWrap: "wrap", gap: 12 }}
            >
              {slots.map((slot) => (
                <KeyCard
                  key={slot.slot_number}
                  slot={slot}
                  width={cardWidth}
                  serverOffset={serverOffset}
                />
              ))}
            </View>
            {!slots.length && (
              <Muted>
                {error ? "Данные ключницы недоступны." : "Загрузка ячеек…"}
              </Muted>
            )}
            <Muted>
              После разрешения доступа у вас есть 15 секунд, чтобы забрать ключ.
            </Muted>
          </>
        ) : (
          <ActivityFeed events={events} />
        )}
      </View>
    </ScrollView>
  );
}
