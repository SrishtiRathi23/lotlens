import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { lazy, Suspense, type ReactNode } from "react";
import { Route, Routes, useLocation, Link } from "react-router-dom";
import { Footer, Page, TopBar } from "./components/Layout";
import Car from "./pages/Car";
import Lot from "./pages/Lot";

// Heavier pages load on demand (Recharts lives in the Evaluation chunk).
const Evaluation = lazy(() => import("./pages/Evaluation"));
const How = lazy(() => import("./pages/How"));
const AdminReset = lazy(() => import("./pages/AdminReset"));

/** Depth page transition: outgoing page scales to 0.98 and fades, incoming rises 12 px (PRD 10.2). */
function Transition({ children }: { children: ReactNode }) {
  const reduce = useReducedMotion();
  if (reduce) return <>{children}</>;
  return (
    <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, scale: 0.98 }}
      transition={{ duration: 0.22, ease: "easeOut" }}>
      {children}
    </motion.div>
  );
}

function NotFound() {
  return (
    <Page>
      <div className="card p-10 text-center">
        <p className="font-semibold">This page does not exist.</p>
        <Link to="/" className="btn btn-ghost mt-4 no-underline">Back to the lot</Link>
      </div>
    </Page>
  );
}

export default function App() {
  const location = useLocation();
  return (
    <div className="min-h-screen flex flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-2 focus:z-50 btn btn-ghost">Skip to content</a>
      <TopBar />
      <div className="flex-1">
        <AnimatePresence mode="wait">
          <Transition key={location.pathname}>
            <Suspense fallback={<Page><div className="card h-64 animate-pulse" /></Page>}>
              <Routes location={location}>
                <Route path="/" element={<Lot />} />
                <Route path="/car/:stockId" element={<Car />} />
                <Route path="/evaluation" element={<Evaluation />} />
                <Route path="/how" element={<How />} />
                <Route path="/admin/reset" element={<AdminReset />} />
                <Route path="*" element={<NotFound />} />
              </Routes>
            </Suspense>
          </Transition>
        </AnimatePresence>
      </div>
      <Footer />
    </div>
  );
}
