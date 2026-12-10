import React, { useRef, useState } from "react";
import { Alert } from "react-native";
import { Button, Card, Muted, Txt } from "./ui";
import CountdownTimer from "./CountdownTimer";
import { useCabinet } from "../context/CabinetContext";
export const statuses = {
  RED: ["#EF4444", "Доступен"],
  BLUE: ["#3B82F6", "Обработка запроса"],
  GREEN: ["#10B981", "Доступ разрешён"],
  GREY: ["#64748B", "Ключ выдан"],
  AMBER: ["#F59E0B", "Тревога"],
};
export default function KeyCard({ slot, width, serverOffset }) {
  const { user, requestKey } = useCabinet();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef(false);
  const [color, label] = statuses[slot.status] || [
    "#64748B",
    "Состояние неизвестно",
  ];
  async function request() {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      await requestKey(slot.slot_number);
    } catch (failure) {
      setError(failure.message);
      Alert.alert("Не удалось запросить ключ", failure.message);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }
  return (
    <Card style={{ width, gap: 12, borderTopColor: color, borderTopWidth: 4 }}>
      <Muted>Ячейка {slot.slot_number}</Muted>
      <Txt
        numberOfLines={1}
        accessibilityLabel={slot.room_name}
        style={{ fontWeight: "700" }}
      >
        {slot.room_name}
      </Txt>
      <Txt>{label}</Txt>
      {slot.status === "RED" && (
        <Button
          label={busy ? "Отправка…" : "Запросить ключ"}
          disabled={busy}
          onPress={request}
        />
      )}
      {slot.status === "BLUE" && <Muted>Проверяем разрешение…</Muted>}
      {slot.status === "GREEN" && (
        <>
          <CountdownTimer
            expiresAt={slot.expires_at}
            serverOffset={serverOffset}
          />
          <Muted>
            {slot.reserved_by_user_id === user.id
              ? "Заберите ключ из ячейки до окончания отсчёта."
              : "Ключ зарезервирован другим сотрудником."}
          </Muted>
        </>
      )}
      {slot.status === "GREY" && (
        <Muted>
          {slot.held_by_user_id === user.id
            ? "Ключ у вас. Для возврата поместите его в ячейку."
            : `Ключ у сотрудника № ${slot.held_by_user_id ?? "—"}`}
        </Muted>
      )}
      {slot.status === "AMBER" && (
        <Txt accessibilityRole="alert" style={{ color: "#F59E0B" }}>
          Несанкционированное извлечение! Обратитесь к службе безопасности.
        </Txt>
      )}
      {!!error && (
        <Txt accessibilityRole="alert" style={{ color: "#EF4444" }}>
          {error}
        </Txt>
      )}
    </Card>
  );
}
