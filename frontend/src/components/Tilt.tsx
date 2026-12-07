import { useReducedMotion } from "framer-motion";
import { useRef, type CSSProperties, type ReactNode } from "react";

/** Pointer tilt (max 6°, perspective 900px) with a white sheen that follows the pointer (PRD 10.2). */
export function Tilt({ children, className = "", max = 6, style, as: Tag = "div", ...rest }:
  { children: ReactNode; className?: string; max?: number; style?: CSSProperties; as?: "div" | "li" | "article" } & Record<string, unknown>) {
  const ref = useRef<HTMLElement | null>(null);
  const sheen = useRef<HTMLSpanElement | null>(null);
  const reduce = useReducedMotion();

  function move(e: React.PointerEvent) {
    if (reduce || !ref.current) return;
    const r = ref.current.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width;
    const y = (e.clientY - r.top) / r.height;
    ref.current.style.transform = `perspective(900px) rotateX(${(0.5 - y) * max}deg) rotateY(${(x - 0.5) * max}deg)`;
    ref.current.style.boxShadow = "var(--elev-2), var(--bevel)";
    if (sheen.current) {
      sheen.current.style.opacity = "1";
      sheen.current.style.background = `radial-gradient(circle at ${x * 100}% ${y * 100}%, rgba(255,255,255,.3), rgba(255,255,255,0) 60%)`;
    }
  }
  function leave() {
    if (!ref.current) return;
    ref.current.style.transform = "";
    ref.current.style.boxShadow = "";
    if (sheen.current) sheen.current.style.opacity = "0";
  }
  const Comp = Tag as "div";
  return (
    <Comp
      ref={ref as React.Ref<HTMLDivElement>}
      onPointerMove={move}
      onPointerLeave={leave}
      className={`relative transition-[transform,box-shadow] duration-150 ease-out will-change-transform ${className}`}
      style={style}
      {...rest}
    >
      {children}
      <span ref={sheen} className="sheen" aria-hidden />
    </Comp>
  );
}
