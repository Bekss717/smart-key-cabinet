import React, { useEffect, useState } from "react";
import { View } from "react-native";
import Svg, { Circle } from "react-native-svg";
import { Txt } from "./ui";
export default function CountdownTimer({ expiresAt, serverOffset = 0 }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 100);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(
    0,
    Math.min(15, (Date.parse(expiresAt) - now - serverOffset) / 1000),
  );
  const circumference = 2 * Math.PI * 40;
  return (
    <View
      accessibilityRole="timer"
      accessibilityLabel={`Осталось ${Math.ceil(seconds)} секунд`}
      style={{ alignItems: "center", gap: 4 }}
    >
      <Svg width={96} height={96} viewBox="0 0 96 96">
        <Circle
          cx={48}
          cy={48}
          r={40}
          stroke="#64748B"
          strokeWidth={6}
          fill="none"
        />
        <Circle
          cx={48}
          cy={48}
          r={40}
          stroke="#10B981"
          strokeWidth={6}
          fill="none"
          strokeDasharray={`${circumference}`}
          strokeDashoffset={circumference * (1 - seconds / 15)}
          transform="rotate(-90 48 48)"
        />
      </Svg>
      <Txt>{Math.ceil(seconds)} сек.</Txt>
    </View>
  );
}
