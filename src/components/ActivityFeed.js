import React from "react";
import { View } from "react-native";
import { Card, Muted, Txt } from "./ui";
const actions = {
  CHECK_OUT: "Выдача ключа",
  CHECK_IN: "Возврат ключа",
  UNAUTHORIZED: "Несанкционированное извлечение",
};
export default function ActivityFeed({ events }) {
  return (
    <View style={{ gap: 10 }}>
      {events.length ? (
        events.map((event) => (
          <Card key={event.id} style={{ gap: 5 }}>
            <Txt>
              {actions[event.action] || "Событие ключницы"} · Ячейка{" "}
              {event.slot_number}
            </Txt>
            <Muted>
              {event.username
                ? `@${event.username}`
                : "Пользователь не определён"}
            </Muted>
            <Muted>
              {new Date(event.timestamp).toLocaleString("ru-RU", {
                day: "2-digit",
                month: "long",
                hour: "2-digit",
                minute: "2-digit",
                hour12: false,
              })}
            </Muted>
          </Card>
        ))
      ) : (
        <Muted>Пока нет событий.</Muted>
      )}
    </View>
  );
}
