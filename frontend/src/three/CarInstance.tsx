import { Html } from "@react-three/drei";
import type { ThreeEvent } from "@react-three/fiber";
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { RoundedBoxGeometry } from "three-stdlib";
import type { LotItem } from "../lib/types";

// Matte paint in graphite / white / sand only (PRD 10.2): no blue anywhere, even for blue cars.
const PAINT = { graphite: "#3A3936", white: "#F4F2EC", sand: "#C9B48A" };
const LIGHT = { late: "#C8372D", at_risk: "#E39B12" };

export function paintFor(colour?: string | null): string {
  const c = (colour || "").toLowerCase();
  if (/(white|silver|pearl|ivory|platinum)/.test(c)) return PAINT.white;
  if (/(black|gr[ae]y|charcoal|graphite|gunmetal|carbon)/.test(c)) return PAINT.graphite;
  return PAINT.sand;
}

export interface Slot { car: LotItem; x: number; z: number; flip: boolean }

/** Bays: two double rows of 15 cars facing each other across aisles (60 bays). */
export function layout(cars: LotItem[]): Slot[] {
  const rows = [-10.5, -5.3, 5.3, 10.5];
  const perRow = 15;
  const pitch = 2.9;
  return cars.slice(0, rows.length * perRow).map((car, i) => {
    const r = Math.floor(i / perRow);
    const c = i % perRow;
    return { car, x: (c - (perRow - 1) / 2) * pitch, z: rows[r], flip: r % 2 === 1 };
  });
}

const tmp = new THREE.Object3D();
const colour = new THREE.Color();

/** All cars as instanced meshes: rounded body, cabin, four wheels and a status light. */
export function CarFleet({ slots, onOpen }: { slots: Slot[]; onOpen: (stockId: string) => void }) {
  const body = useRef<THREE.InstancedMesh>(null);
  const cabin = useRef<THREE.InstancedMesh>(null);
  const wheels = useRef<THREE.InstancedMesh>(null);
  const lights = useRef<THREE.InstancedMesh>(null);
  const [hover, setHover] = useState<number | null>(null);
  const n = slots.length;

  const geo = useMemo(() => ({
    body: new RoundedBoxGeometry(1.9, 0.62, 4.3, 3, 0.22),
    cabin: new RoundedBoxGeometry(1.62, 0.55, 2.3, 3, 0.2),
    wheel: new THREE.CylinderGeometry(0.36, 0.36, 0.28, 14).rotateZ(Math.PI / 2),
    light: new THREE.SphereGeometry(0.24, 16, 12),
  }), []);

  useLayoutEffect(() => {
    if (!body.current || !cabin.current || !wheels.current || !lights.current) return;
    slots.forEach((s, i) => {
      const dir = s.flip ? -1 : 1;
      tmp.rotation.set(0, 0, 0);
      tmp.scale.set(1, 1, 1);
      tmp.position.set(s.x, 0.62, s.z);
      tmp.updateMatrix();
      body.current!.setMatrixAt(i, tmp.matrix);
      body.current!.setColorAt(i, colour.set(paintFor(s.car.colour)));
      tmp.position.set(s.x, 1.16, s.z - 0.25 * dir);
      tmp.updateMatrix();
      cabin.current!.setMatrixAt(i, tmp.matrix);
      cabin.current!.setColorAt(i, colour.set(paintFor(s.car.colour)).multiplyScalar(0.82));
      [[-0.92, 1.35], [0.92, 1.35], [-0.92, -1.35], [0.92, -1.35]].forEach(([wx, wz], k) => {
        tmp.position.set(s.x + wx, 0.36, s.z + wz);
        tmp.updateMatrix();
        wheels.current!.setMatrixAt(i * 4 + k, tmp.matrix);
      });
      const lit = s.car.status === "late" || s.car.status === "at_risk";
      tmp.position.set(s.x, 2.05, s.z);
      tmp.scale.setScalar(lit ? 1 : 0.0001);
      tmp.updateMatrix();
      lights.current!.setMatrixAt(i, tmp.matrix);
      lights.current!.setColorAt(i, colour.set(lit ? LIGHT[s.car.status as "late" | "at_risk"] : "#8C867C"));
    });
    for (const m of [body.current, cabin.current, wheels.current, lights.current]) {
      m.instanceMatrix.needsUpdate = true;
      if (m.instanceColor) m.instanceColor.needsUpdate = true;
      m.computeBoundingSphere();
    }
  }, [slots]);

  useLayoutEffect(() => {
    document.body.style.cursor = hover !== null ? "pointer" : "";
    return () => { document.body.style.cursor = ""; };
  }, [hover]);

  const pick = (e: ThreeEvent<PointerEvent | MouseEvent>) => (e.instanceId === undefined ? null : e.instanceId);
  const hovered = hover !== null ? slots[hover] : null;

  return (
    <group>
      <instancedMesh ref={body} args={[geo.body, undefined, n]}
        onPointerMove={(e) => { e.stopPropagation(); setHover(pick(e)); }}
        onPointerOut={() => setHover(null)}
        onClick={(e) => { e.stopPropagation(); const i = pick(e); if (i !== null) onOpen(slots[i].car.stock_id); }}>
        <meshStandardMaterial roughness={0.72} metalness={0.05} />
      </instancedMesh>
      <instancedMesh ref={cabin} args={[geo.cabin, undefined, n]}>
        <meshStandardMaterial roughness={0.5} metalness={0.05} />
      </instancedMesh>
      <instancedMesh ref={wheels} args={[geo.wheel, undefined, n * 4]}>
        <meshStandardMaterial color="#2B2A27" roughness={0.9} />
      </instancedMesh>
      <instancedMesh ref={lights} args={[geo.light, undefined, n]}>
        <meshBasicMaterial toneMapped={false} />
      </instancedMesh>
      {hovered && (
        <Html position={[hovered.x, 2.9, hovered.z]} center zIndexRange={[20, 0]} style={{ pointerEvents: "none" }}>
          <div className="chip bg-white text-ink shadow-elev-2 border border-line whitespace-nowrap">
            <span className="num">#{hovered.car.stock_id}</span>
            <span className={hovered.car.status === "late" ? "text-red-600" : hovered.car.status === "at_risk" ? "text-amber-800" : "text-ink-2"}>
              {hovered.car.status === "late" ? "Late" : hovered.car.status === "at_risk" ? "At risk" : "On track"}
            </span>
          </div>
        </Html>
      )}
    </group>
  );
}
