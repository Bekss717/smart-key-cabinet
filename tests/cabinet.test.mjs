import test from "node:test";
import assert from "node:assert/strict";
import {
  cabinetReducer as reduce,
  initialCabinet,
  userHistory,
} from "../src/domain/cabinet.mjs";
const alex = { id: "alex", username: "alex" };
const other = { id: "other", username: "other" };
const action = (type, now, user = alex, slotId = "K01") => ({
  type,
  now,
  user,
  slotId,
});
function granted() {
  return reduce(
    reduce(initialCabinet(0), action("REQUEST", 0)),
    action("TICK", 1500),
  );
}
test("full request, processing, grant, checkout and return lifecycle", () => {
  let state = reduce(initialCabinet(0), action("REQUEST", 100));
  assert.equal(state.slots[0].status, "processing");
  state = reduce(state, action("TICK", 1599));
  assert.equal(state.slots[0].status, "processing");
  state = reduce(state, action("TICK", 1600));
  assert.equal(state.slots[0].status, "granted");
  assert.equal(state.slots[0].expiresAt, 16600);
  state = reduce(state, action("PULL", 2000));
  assert.equal(state.slots[0].status, "taken");
  assert.equal(state.slots[0].holder.id, "alex");
  state = reduce(state, action("RETURN", 3000));
  assert.equal(state.slots[0].status, "available");
  assert.deepEqual(
    userHistory(state.events, "alex").map((e) => e.type),
    ["return", "checkout"],
  );
});
test("duplicate request cannot extend reservation; duplicate pull cannot log twice", () => {
  let state = granted();
  assert.equal(reduce(state, action("REQUEST", 3000)), state);
  state = reduce(state, action("PULL", 3000));
  assert.equal(reduce(state, action("PULL", 3001)), state);
  assert.equal(userHistory(state.events, "alex").length, 1);
});
test("exact deadline rejects key pull even if no timer tick arrived", () => {
  const state = reduce(granted(), action("PULL", 16500));
  assert.equal(state.slots[0].status, "available");
  assert.equal(userHistory(state.events, "alex").length, 0);
});
test("background suspension never starts a fresh reservation window", () => {
  let state = reduce(initialCabinet(0), action("REQUEST", 0));
  state = reduce(state, action("TICK", 60000));
  assert.equal(state.slots[0].status, "available");
});
test("wrong user cannot take or return another user key", () => {
  const state = granted();
  assert.equal(reduce(state, action("PULL", 2000, other)), state);
  const taken = reduce(state, action("PULL", 2000));
  assert.equal(reduce(taken, action("RETURN", 3000, other)), taken);
});
test("unauthorized pull cancels processing and stays alert until physical restore", () => {
  let state = reduce(initialCabinet(0), action("REQUEST", 0));
  state = reduce(state, action("UNAUTHORIZED", 100));
  state = reduce(state, action("TICK", 2000));
  assert.equal(state.slots[0].status, "alert");
  assert.equal(state.events[0].type, "alert");
  assert.equal(state.events[0].userId, null);
  assert.equal(reduce(state, action("REQUEST", 2100)), state);
  assert.equal(
    reduce(state, action("RESTORE", 2200)).slots[0].status,
    "available",
  );
});
test("logout cancels pending grants but preserves physical checkouts", () => {
  assert.equal(
    reduce(granted(), action("LOGOUT", 2000)).slots[0].status,
    "available",
  );
  const taken = reduce(granted(), action("PULL", 2000));
  assert.equal(reduce(taken, action("LOGOUT", 3000)).slots[0].status, "taken");
});
test("my history excludes other users and non-checkout events", () => {
  let state = reduce(granted(), action("PULL", 2000));
  state = reduce(state, action("UNAUTHORIZED", 3000, alex, "K03"));
  assert.equal(state.events.length, 3);
  assert.deepEqual(
    userHistory(state.events, "alex").map((e) => e.slotId),
    ["K01"],
  );
});
test("different slots have independent deadlines", () => {
  let state = reduce(initialCabinet(0), action("REQUEST", 0));
  state = reduce(state, action("REQUEST", 5000, alex, "K03"));
  state = reduce(state, action("TICK", 16500));
  assert.equal(state.slots[0].status, "available");
  assert.equal(state.slots[2].status, "granted");
  assert.equal(state.slots[2].expiresAt, 21500);
});
