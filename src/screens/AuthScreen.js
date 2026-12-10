import React, { useRef, useState } from "react";
import {
  Alert,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  View,
} from "react-native";
import {
  Brand,
  Button,
  Card,
  Field,
  IconButton,
  Muted,
  Row,
  Title,
  Txt,
} from "../components/ui";
import { useCabinet } from "../context/CabinetContext";
import { useTheme } from "../context/ThemeContext";

export default function AuthScreen() {
  const [isRegister, setIsRegister] = useState(false);
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [visible, setVisible] = useState(false);
  const [loading, setLoading] = useState(false);
  const inFlight = useRef(false);
  const { signIn, register, signInDemo } = useCabinet();
  const { mode, toggle } = useTheme();

  function showError(message) {
    setError(message); // Inline fallback also works on Expo web.
    Alert.alert(
      isRegister ? "Не удалось зарегистрироваться" : "Не удалось войти",
      message,
    );
  }
  async function submit(demo = false) {
    if (inFlight.current) return;
    if (
      !demo &&
      (!username.trim() ||
        !password ||
        (isRegister &&
          (!fullName.trim() ||
            !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()) ||
            password.length < 8 ||
            username.trim().length < 3)))
    ) {
      showError(
        "Заполните все поля. При регистрации имя должно содержать от 3 символов, пароль — от 8.",
      );
      return;
    }
    inFlight.current = true;
    setLoading(true);
    setError("");
    try {
      // App.js renders the dashboard only after context receives a DB-backed user.
      // No navigate(), local identity generation or fallback on a failed request.
      if (demo) await signInDemo();
      else if (isRegister) await register(fullName, email, username, password);
      else await signIn(username, password);
      setPassword("");
    } catch (failure) {
      showError(
        failure.message || "Не удалось выполнить запрос. Повторите попытку.",
      );
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  }

  return (
    <KeyboardAvoidingView
      style={{ flex: 1 }}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      <ScrollView
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={{
          flexGrow: 1,
          padding: 24,
          justifyContent: "center",
        }}
      >
        <View
          style={{ width: "100%", maxWidth: 450, alignSelf: "center", gap: 28 }}
        >
          <Row>
            <View style={{ flex: 1 }}>
              <Brand />
            </View>
            <IconButton
              name={mode === "dark" ? "sun" : "moon"}
              label="Переключить тему"
              onPress={toggle}
            />
          </Row>
          <View>
            <Title>{isRegister ? "Создать аккаунт" : "Добро пожаловать"}</Title>
            <Muted style={{ marginTop: 8 }}>
              Войдите в аккаунт или зарегистрируйтесь для доступа к ключнице.
            </Muted>
          </View>
          <Card style={{ gap: 18 }}>
            <Row style={{ flexWrap: "wrap" }}>
              {[false, true].map((value) => (
                <View key={String(value)} style={{ flexGrow: 1 }}>
                  <Button
                    accessibilityRole="tab"
                    accessibilityState={{ selected: isRegister === value }}
                    secondary={isRegister !== value}
                    label={value ? "Регистрация" : "Вход"}
                    disabled={loading}
                    onPress={() => {
                      setIsRegister(value);
                      setError("");
                      setPassword("");
                      setVisible(false);
                    }}
                  />
                </View>
              ))}
            </Row>
            {isRegister && (
              <View style={{ gap: 7 }}>
                <Txt>ФИО</Txt>
                <Field
                  accessibilityLabel="ФИО"
                  placeholder="Иван Иванов"
                  value={fullName}
                  onChangeText={setFullName}
                  editable={!loading}
                  autoComplete="name"
                  maxLength={150}
                />
              </View>
            )}

            {isRegister && (
              <View style={{ gap: 7 }}>
                <Txt>Электронная почта</Txt>
                <Field
                  accessibilityLabel="Электронная почта"
                  placeholder="ivan@example.com"
                  value={email}
                  onChangeText={setEmail}
                  editable={!loading}
                  autoCapitalize="none"
                  autoCorrect={false}
                  autoComplete="email"
                  keyboardType="email-address"
                  maxLength={254}
                />
              </View>
            )}
            <View style={{ gap: 7 }}>
              <Txt>{isRegister ? "Имя пользователя" : "Логин или Email"}</Txt>
              <Field
                accessibilityLabel={
                  isRegister ? "Имя пользователя" : "Логин или Email"
                }
                placeholder={isRegister ? "ivan" : "ivan или ivan@example.com"}
                value={username}
                onChangeText={setUsername}
                editable={!loading}
                autoCapitalize="none"
                autoCorrect={false}
                autoComplete="username"
                maxLength={isRegister ? 80 : 254}
              />
            </View>
            <View style={{ gap: 7 }}>
              <Txt>Пароль</Txt>
              <Field
                accessibilityLabel="Пароль"
                placeholder="Введите пароль"
                secureTextEntry={!visible}
                value={password}
                onChangeText={setPassword}
                editable={!loading}
                autoCapitalize="none"
                autoCorrect={false}
                autoComplete={isRegister ? "new-password" : "current-password"}
                maxLength={256}
                onSubmitEditing={() => submit()}
                returnKeyType="go"
              />
              <Button
                secondary
                label={visible ? "Скрыть пароль" : "Показать пароль"}
                onPress={() => setVisible((value) => !value)}
              />
            </View>
            {!!error && (
              <Txt
                accessibilityRole="alert"
                accessibilityLiveRegion="assertive"
                style={{ color: "#EF4444", fontSize: 13 }}
              >
                {error}
              </Txt>
            )}
            <Button
              label={
                loading
                  ? "Подождите…"
                  : isRegister
                    ? "Зарегистрироваться"
                    : "Войти"
              }
              disabled={loading}
              icon="arrow"
              onPress={() => submit()}
            />
          </Card>
          {!isRegister && (
            <Button
              label="Войти как Гость / Тест"
              disabled={loading}
              onPress={() => submit(true)}
            />
          )}
          <Muted style={{ textAlign: "center", fontSize: 12 }}>
            Новый аккаунт создаётся с ролью сотрудника. Пароль при регистрации:
            от 8 до 256 символов.
          </Muted>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
