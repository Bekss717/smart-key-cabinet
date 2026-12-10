import React, { createContext, useContext, useState } from "react";
import { ThemeProvider as StyledProvider } from "styled-components/native";
const Context = createContext();
const themes = {
  dark: {
    background: "#0F172A",
    card: "#1E293B",
    text: "#F8FAFC",
    accent: "#3B82F6",
    muted: "#B4C1D4",
    border: "#475569",
    input: "#162135",
  },
  light: {
    background: "#F8FAFC",
    card: "#FFFFFF",
    text: "#0F172A",
    accent: "#2563EB",
    muted: "#52627A",
    border: "#CBD5E1",
    input: "#F1F5F9",
  },
};
export function ThemeProvider({ children }) {
  const [mode, setMode] = useState("dark");
  const toggle = () =>
    setMode((value) => (value === "dark" ? "light" : "dark"));
  return (
    <Context.Provider value={{ mode, toggle, theme: themes[mode] }}>
      <StyledProvider theme={themes[mode]}>{children}</StyledProvider>
    </Context.Provider>
  );
}
export const useTheme = () => useContext(Context);
