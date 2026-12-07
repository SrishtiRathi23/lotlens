import { animate, useReducedMotion } from "framer-motion";
import { useEffect, useRef, useState } from "react";

/** Animates a number from 0 (or its previous value) in 600 ms, ease-out (PRD 10.2). */
export function CountUp({ value, format = (n) => Math.round(n).toLocaleString("en-US"), duration = 0.6 }:
  { value: number; format?: (n: number) => string; duration?: number }) {
  const reduce = useReducedMotion();
  const [shown, setShown] = useState(reduce ? value : 0);
  const from = useRef(0);
  useEffect(() => {
    if (reduce) {
      setShown(value);
      return;
    }
    const controls = animate(from.current, value, { duration, ease: "easeOut", onUpdate: (v) => setShown(v) });
    from.current = value;
    return () => controls.stop();
  }, [value, reduce, duration]);
  return <span>{format(shown)}</span>;
}
