import { ContactShadows } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useQuery } from "@tanstack/react-query";
import { useReducedMotion } from "framer-motion";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import type { LotItem } from "../lib/types";
import { CarFleet, layout } from "./CarInstance";

const MAX_CARS = 60;

/** Up to 60 cars: every demo car first, then a sample that keeps the lot's share of
 *  late, at-risk and on-track cars (deterministic, so the scene is the same on every load). */
export function sampleLot(items: LotItem[], max = MAX_CARS): LotItem[] {
  const heroes = items.filter((c) => c.is_hero);
  const rest = items.filter((c) => !c.is_hero);
  const room = Math.max(0, max - heroes.length);
  const groups: Record<string, LotItem[]> = {};
  rest.forEach((c) => { (groups[c.status] ||= []).push(c); });
  const picked: LotItem[] = [];
  for (const list of Object.values(groups)) {
    const k = Math.round((list.length / Math.max(rest.length, 1)) * room);
    const step = list.length / Math.max(k, 1);
    for (let i = 0; i < k && picked.length < room; i++) picked.push(list[Math.floor(i * step)]);
  }
  const out = [...heroes, ...picked].slice(0, max);
  // interleave so lights spread across the lot instead of clustering
  return out.map((c, i) => ({ c, key: (i * 37) % out.length })).sort((a, b) => a.key - b.key).map((x) => x.c);
}

function Drift({ enabled }: { enabled: boolean }) {
  const { camera } = useThree();
  useFrame(({ clock }) => {
    const t = enabled ? clock.getElapsedTime() : 0;
    const a = Math.sin(t * 0.06) * 0.22;
    camera.position.set(Math.sin(a) * 34, 25 + Math.sin(t * 0.09) * 0.6, Math.cos(a) * 34);
    camera.lookAt(0, 0, 0);
  });
  return null;
}

function Ground() {
  const lines = useMemo(() => {
    const out: { x: number; z: number; w: number; d: number }[] = [];
    const rows = [-10.5, -5.3, 5.3, 10.5];
    for (const z of rows) for (let c = 0; c <= 15; c++) out.push({ x: (c - 7.5) * 2.9, z, w: 0.08, d: 4.8 });
    for (const z of [-7.9, 7.9]) out.push({ x: 0, z, w: 2.9 * 15, d: 0.08 });
    return out;
  }, []);
  return (
    <group>
      <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
        <planeGeometry args={[120, 80]} />
        <meshStandardMaterial color="#E7E3DB" roughness={1} />
      </mesh>
      {lines.map((l, i) => (
        <mesh key={i} rotation={[-Math.PI / 2, 0, 0]} position={[l.x, 0.01, l.z]}>
          <planeGeometry args={[l.w, l.d]} />
          <meshBasicMaterial color="#FFFFFF" toneMapped={false} />
        </mesh>
      ))}
      {/* curbs */}
      {[-14, 14].map((z) => (
        <mesh key={z} position={[0, 0.12, z]}><boxGeometry args={[46, 0.24, 0.5]} /><meshStandardMaterial color="#D6D0C4" roughness={0.9} /></mesh>
      ))}
    </group>
  );
}

export default function LotScene({ ariaLabel }: { ariaLabel: string }) {
  const q = useQuery({ queryKey: ["lot"], queryFn: api.lot, staleTime: 60_000 });
  const navigate = useNavigate();
  const reduce = useReducedMotion();
  const wrap = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(true);
  const slots = useMemo(() => layout(sampleLot(q.data?.items || [])), [q.data]);

  // pause rendering when the canvas is off-screen or the tab is hidden
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => setVisible(e.isIntersecting && document.visibilityState === "visible"), { threshold: 0.05 });
    io.observe(el);
    const onVis = () => setVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", onVis);
    return () => { io.disconnect(); document.removeEventListener("visibilitychange", onVis); };
  }, []);

  const frameloop = !visible ? "never" : reduce ? "demand" : "always";
  return (
    <div ref={wrap} className="w-full h-full" aria-label={ariaLabel} role="img">
      <Canvas frameloop={frameloop} dpr={[1, 1.75]} camera={{ position: [0, 25, 34], fov: 32, near: 1, far: 200 }}
        gl={{ antialias: true, powerPreference: "high-performance" }}>
        <color attach="background" args={["#ECE9E2"]} />
        <fog attach="fog" args={["#ECE9E2", 55, 110]} />
        <hemisphereLight args={["#FFFFFF", "#D9D3C7", 1.0]} />
        <directionalLight position={[14, 22, 10]} intensity={1.5} color="#FFF6E8" />
        <Ground />
        {slots.length > 0 && <CarFleet slots={slots} onOpen={(id) => navigate(`/car/${id}`)} />}
        <ContactShadows position={[0, 0.02, 0]} opacity={0.38} scale={70} blur={2.2} far={4} resolution={1024} frames={slots.length ? 1 : 0} color="#1D1C1A" />
        <Drift enabled={!reduce} />
      </Canvas>
    </div>
  );
}
