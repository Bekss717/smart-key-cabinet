import React, {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import {
  signInWithCredentials,
  registerWithCredentials,
  demoSignIn,
} from "../services/auth.mjs";
const Context = createContext();
const baseUrl = (process.env.EXPO_PUBLIC_API_URL || "").replace(/\/+$/, "");
export function CabinetProvider({ children }) {
  const [session, setSession] = useState(null);
  const [snapshot, setSnapshot] = useState({ slots: [], alerts: [] });
  const [events, setEvents] = useState([]);
  const [myEvents, setMyEvents] = useState([]);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const generation = useRef(0);
  const logout = () => {
    generation.current++;
    setSession(null);
    setSnapshot({ slots: [], alerts: [] });
    setEvents([]);
    setMyEvents([]);
    setError("");
    setToast("");
  };
  useEffect(
    () => () => {
      generation.current++;
    },
    [],
  );
  async function authorize(action) {
    const attempt = ++generation.current;
    setSession(null);
    await action((value) => {
      if (attempt === generation.current) {
        setSession(value);
        setToast("Вход выполнен успешно");
      }
    });
  }
  const signIn = (username, password) =>
    authorize((commit) => signInWithCredentials(username, password, commit));
  const register = (name, email, username, password) =>
    authorize((commit) =>
      registerWithCredentials(name, email, username, password, commit),
    );
  const signInDemo = () => authorize((commit) => demoSignIn(commit));
  async function api(path, body, signal) {
    const controller = new AbortController();
    const abort = () => controller.abort();
    signal?.addEventListener("abort", abort);
    if (signal?.aborted) controller.abort();
    const timeout = setTimeout(abort, 10000);
    try {
      const response = await fetch(`${baseUrl}${path}`, {
        signal: controller.signal,
        method: body ? "POST" : "GET",
        headers: {
          Authorization: `Bearer ${session.accessToken}`,
          "Content-Type": "application/json",
        },
        ...(body ? { body: JSON.stringify(body) } : {}),
      });
      if (response.status === 401)
        throw new Error("Сеанс истёк. Выйдите и войдите снова.");
      if (!response.ok) {
        const data = await response.json().catch(() => null);
        throw new Error(
          typeof data?.detail === "string" && /[А-Яа-яЁё]/.test(data.detail)
            ? data.detail
            : "Не удалось выполнить запрос. Повторите позже.",
        );
      }
      return await response.json();
    } catch (failure) {
      if (failure.name === "AbortError")
        throw new Error("Сервер не ответил вовремя.");
      if (failure instanceof TypeError)
        throw new Error("Нет соединения с сервером.");
      throw failure;
    } finally {
      clearTimeout(timeout);
      signal?.removeEventListener("abort", abort);
    }
  }
  useEffect(() => {
    if (!session) return;
    let active = true;
    let timer;
    const controller = new AbortController();
    const seen = new Set();
    let latestBoot;
    let latestRevision = -1;
    const accept = (data) => {
      if (!active || !Array.isArray(data.slots)) return;
      if (data.boot_id === latestBoot && data.revision < latestRevision) return;
      latestBoot = data.boot_id;
      latestRevision = data.revision;
      setSnapshot({
        ...data,
        serverOffset: Date.parse(data.server_time) - Date.now(),
      });
      for (const alert of data.alerts || [])
        if (!seen.has(alert.id)) {
          seen.add(alert.id);
          setToast(
            `Тревога! Несанкционированное извлечение ключа из ячейки ${alert.slot_number}.`,
          );
        }
    };
    // REST recovers missed events; WebSocket delivers cabinet changes immediately.
    async function refresh() {
      try {
        const [data, logs, mine] = await Promise.all([
          api("/api/keys", undefined, controller.signal),
          api("/api/logs", undefined, controller.signal),
          api("/api/logs?mine=true", undefined, controller.signal),
        ]);
        if (active) {
          accept(data);
          setEvents(logs.items);
          setMyEvents(mine.items);
          setError("");
        }
      } catch (failure) {
        if (active) setError(failure.message);
      } finally {
        if (active) timer = setTimeout(refresh, 2000);
      }
    }
    refresh();
    const socket = new WebSocket(`${baseUrl.replace(/^http/, "ws")}/ws/live`);
    socket.onopen = () =>
      socket.send(JSON.stringify({ type: "auth", token: session.accessToken }));
    socket.onmessage = (event) => {
      try {
        accept(JSON.parse(event.data));
      } catch {
        /* REST refresh remains available. */
      }
    };
    socket.onerror = () => {};
    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
      socket.close();
    };
  }, [session]);
  const requestKey = (number) =>
    api("/api/keys/request", { slot_number: number, user_id: session.user.id });
  return (
    <Context.Provider
      value={{
        user: session?.user,
        signIn,
        signInDemo,
        register,
        logout,
        ...snapshot,
        events,
        myEvents,
        error,
        toast,
        dismissToast: () => setToast(""),
        requestKey,
      }}
    >
      {children}
    </Context.Provider>
  );
}
export const useCabinet = () => useContext(Context);
