import React from "react";
import Svg, { Path, Circle } from "react-native-svg";
import { Pressable } from "react-native";
import styled from "styled-components/native";
import { useTheme } from "../context/ThemeContext";
export const Txt = styled.Text`
  color: ${(p) => p.theme.text};
  font-size: 16px;
  line-height: 24px;
`;
export const Muted = styled(Txt)`
  color: ${(p) => p.theme.muted};
  font-size: 14px;
  line-height: 21px;
`;
export const Title = styled(Txt)`
  font-size: 26px;
  line-height: 34px;
  font-weight: 700;
`;
export const Card = styled.View`
  background-color: ${(p) => p.theme.card};
  border: 1px solid ${(p) => p.theme.border};
  border-radius: 18px;
  padding: 18px;
`;
export const Row = styled.View`
  flex-direction: row;
  align-items: center;
  gap: 10px;
`;
export const Field = styled.TextInput.attrs((p) => ({
  placeholderTextColor: p.theme.muted,
}))`
  background-color: ${(p) => p.theme.input};
  color: ${(p) => p.theme.text};
  border: 1px solid ${(p) => p.theme.border};
  border-radius: 10px;
  padding: 12px;
  min-height: 50px;
  font-size: 16px;
`;
export function Button({ label, onPress, disabled, secondary, ...rest }) {
  const { theme } = useTheme();
  return (
    <Pressable
      {...rest}
      accessibilityRole={rest.accessibilityRole || "button"}
      accessibilityState={{ disabled: !!disabled, ...rest.accessibilityState }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => ({
        minHeight: 48,
        padding: 12,
        borderRadius: 10,
        alignItems: "center",
        justifyContent: "center",
        backgroundColor: secondary ? theme.input : theme.accent,
        opacity: disabled ? 0.5 : pressed ? 0.75 : 1,
      })}
    >
      <Txt
        style={{
          color: secondary ? theme.text : "#FFF",
          fontWeight: "600",
          textAlign: "center",
        }}
      >
        {label}
      </Txt>
    </Pressable>
  );
}
export function IconButton({ name, label, onPress }) {
  const { theme } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      style={{
        minWidth: 48,
        minHeight: 48,
        alignItems: "center",
        justifyContent: "center",
        borderRadius: 10,
        backgroundColor: theme.input,
      }}
    >
      <Svg
        width={24}
        height={24}
        viewBox="0 0 24 24"
        fill="none"
        stroke={theme.text}
        strokeWidth={1.8}
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {name === "sun" ? (
          <>
            <Circle cx={12} cy={12} r={4} />
            <Path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5" />
          </>
        ) : name === "moon" ? (
          <Path d="M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11Z" />
        ) : (
          <>
            <Path d="M4 7h16M4 12h16M4 17h16" />
            <Circle cx={8} cy={7} r={2} fill={theme.input} />
            <Circle cx={16} cy={12} r={2} fill={theme.input} />
            <Circle cx={10} cy={17} r={2} fill={theme.input} />
          </>
        )}
      </Svg>
    </Pressable>
  );
}
export function Brand() {
  return <Txt style={{ fontWeight: "700", fontSize: 20 }}>Умная ключница</Txt>;
}
