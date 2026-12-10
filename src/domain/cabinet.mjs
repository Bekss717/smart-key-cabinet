export const PROCESS_MS = 1500;
export const WINDOW_MS = 15000;
export const STATUS = {
  available: { label: "Available", color: "#EF4444" },
  processing: { label: "Processing", color: "#3B82F6" },
  granted: { label: "Access granted", color: "#10B981" },
  taken: { label: "In use", color: "#64748B" },
  alert: { label: "Unauthorized extraction", color: "#F59E0B" },
};

export function initialCabinet(now = Date.now()) {
  const rooms = [
    "Main entrance",
    "Meeting room A",
    "Server room",
    "Design studio",
    "Equipment storage",
    "Operations office",
    "Research & development laboratory",
    "Rooftop access",
  ];
  const slots = rooms.map((room, i) => ({
    id: `K${String(i + 1).padStart(2, "0")}`,
    room,
    zone: i < 4 ? "Ground floor" : "First floor",
    status: "available",
  }));
  slots[1] = {
    ...slots[1],
    status: "taken",
    holder: { id: "maya", username: "maya" },
    takenAt: now - 18 * 60000,
  };
  return {
    slots,
    events: [
      {
        id: "seed-1",
        type: "checkout",
        slotId: "K02",
        room: rooms[1],
        userId: "maya",
        username: "maya",
        at: now - 18 * 60000,
      },
    ],
  };
}

// Pure transitions form the mock device boundary. In production, only apply
// versioned, authoritative server snapshots/events; the phone never grants access.
export function cabinetReducer(state, action) {
  const now = action.now;
  let events = state.events;
  function event(slot, type, user) {
    events = [
      {
        id: `${action.eventId || now}-${slot.id}-${type}`,
        type,
        slotId: slot.id,
        room: slot.room,
        userId: user?.id ?? null,
        username: user?.username ?? "unknown",
        at: now,
      },
      ...events,
    ].slice(0, 500);
  }
  const slots = state.slots.map((slot) => {
    // Expiry is checked before EVERY action, not only when the interval fires.
    if (slot.status === "granted" && now >= slot.expiresAt) {
      event(slot, "expired", slot.reservedBy);
      slot = clearSlot(slot);
    }
    if (action.type === "TICK") {
      if (slot.status === "processing" && now >= slot.readyAt) {
        const expiresAt = slot.readyAt + WINDOW_MS;
        if (now >= expiresAt) {
          event(slot, "expired", slot.reservedBy);
          return clearSlot(slot);
        }
        return { ...slot, status: "granted", expiresAt };
      }
      return slot;
    }
    if (
      action.type === "LOGOUT" &&
      slot.reservedBy?.id === action.user.id &&
      ["processing", "granted"].includes(slot.status)
    )
      return clearSlot(slot);
    if (slot.id !== action.slotId) return slot;
    switch (action.type) {
      case "REQUEST":
        if (slot.status !== "available" || !action.user) return slot;
        return {
          ...slot,
          status: "processing",
          readyAt: now + PROCESS_MS,
          reservedBy: action.user,
        };
      case "PULL":
        if (
          slot.status !== "granted" ||
          slot.reservedBy?.id !== action.user?.id
        )
          return slot;
        event(slot, "checkout", action.user);
        return {
          ...clearSlot(slot),
          status: "taken",
          holder: action.user,
          takenAt: now,
        };
      case "RETURN":
        if (slot.status !== "taken" || slot.holder?.id !== action.user?.id)
          return slot;
        event(slot, "return", action.user);
        return clearSlot(slot);
      case "UNAUTHORIZED":
        if (!["available", "processing"].includes(slot.status)) return slot;
        event(slot, "alert");
        return { ...clearSlot(slot), status: "alert" };
      case "RESTORE":
        if (slot.status !== "alert") return slot;
        event(slot, "restored");
        return clearSlot(slot);
      default:
        return slot;
    }
  });
  if (
    events === state.events &&
    slots.every((slot, i) => slot === state.slots[i])
  )
    return state;
  return { slots, events };
}

function clearSlot({ id, room, zone }) {
  return { id, room, zone, status: "available" };
}
export function userHistory(events, userId) {
  return events.filter(
    (event) =>
      event.userId === userId && ["checkout", "return"].includes(event.type),
  );
}
