// Expo substitutes this public setting into the bundle. It contains no secret.
const configuredUrl = process.env.EXPO_PUBLIC_API_URL;

export async function authenticate(
  username,
  password,
  {
    baseUrl = configuredUrl,
    fetchImpl = globalThis.fetch,
    timeoutMs = 10000,
    fullName,
    email,
    demo = false,
  } = {},
) {
  if (!baseUrl || !/^https?:\/\//i.test(baseUrl)) {
    throw new Error("Укажите адрес сервера в EXPO_PUBLIC_API_URL.");
  }
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetchImpl(
      `${baseUrl.replace(/\/+$/, "")}/api/auth/${demo ? "demo" : fullName === undefined ? "login" : "register"}`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: demo
          ? undefined
          : JSON.stringify({
            username: username.trim(),
            password,
            ...(fullName === undefined
              ? {}
              : { full_name: fullName.trim(), email: email.trim() }),
          }),
        signal: controller.signal,
      },
    );
    if (response.status === 403)
      throw new Error("Демовход отключён. Войдите в свой аккаунт.");
    if (response.status === 409)
      throw new Error("Это имя пользователя или адрес почты уже занят.");
    if (response.status === 401) throw new Error("Неверный логин или пароль.");
    if (response.status === 429)
      throw new Error("Слишком много попыток. Повторите через минуту.");
    if (response.status === 422)
      throw new Error(
        "Проверьте поля: ФИО до 150 символов, имя 3–80, корректная почта до 254 символов, новый пароль 8–256.",
      );
    if (!response.ok)
      throw new Error("Не удалось выполнить запрос. Повторите позже.");
    let data;
    try {
      data = await response.json();
    } catch {
      throw new Error("Сервер вернул некорректный ответ.");
    }
    // Never authorize navigation for a 200 response without a valid session shape.
    if (
      !data ||
      typeof data.access_token !== "string" ||
      !data.access_token ||
      data.token_type !== "bearer" ||
      !Number.isInteger(data.user?.id) ||
      data.user.id <= 0 ||
      typeof data.user.username !== "string" ||
      !data.user.username ||
      typeof data.user.full_name !== "string" ||
      !["employee", "admin"].includes(data.user.role)
    ) {
      throw new Error("Сервер вернул некорректный ответ.");
    }
    return {
      accessToken: data.access_token,
      user: {
        ...data.user,
        name: data.user.full_name || data.user.username,
      },
    };
  } catch (error) {
    if (error.name === "AbortError")
      throw new Error("Сервер не ответил вовремя. Повторите попытку.");
    if (error instanceof TypeError)
      throw new Error(
        "Не удалось подключиться к серверу. Проверьте соединение и адрес сервера.",
      );
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

// The only login path commits a session AFTER the server accepts credentials.
export async function signInWithCredentials(
  username,
  password,
  commitSession,
  options,
) {
  const session = await authenticate(username, password, options);
  commitSession(session);
  return session.user;
}

export async function registerWithCredentials(
  fullName,
  email,
  username,
  password,
  commitSession,
  options = {},
) {
  const session = await authenticate(username, password, {
    ...options,
    fullName,
    email,
  });
  commitSession(session);
  return session.user;
}

export async function demoSignIn(commitSession, options = {}) {
  const session = await authenticate("", "", { ...options, demo: true });
  commitSession(session);
  return session.user;
}
