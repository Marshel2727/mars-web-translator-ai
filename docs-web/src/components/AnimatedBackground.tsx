"use client";

import { motion, useReducedMotion } from "framer-motion";

export function AnimatedBackground() {
  const shouldReduceMotion = useReducedMotion();

  return (
    <div
      aria-hidden="true"
      className="fixed inset-0 -z-10 overflow-hidden pointer-events-none select-none bg-canvas transition-colors duration-300"
    >
      {/* Layer 1: Subtle Dot Grid with soft radial edge fade */}
      <div
        className="absolute inset-0"
        style={{
          backgroundImage: "radial-gradient(var(--dot-color) 1px, transparent 1px)",
          backgroundSize: "24px 24px",
          maskImage:
            "radial-gradient(ellipse 75% 65% at 50% 25%, #000 35%, transparent 100%)",
          WebkitMaskImage:
            "radial-gradient(ellipse 75% 65% at 50% 25%, #000 35%, transparent 100%)",
        }}
      />

      {/* Layer 2: Floating Aurora Orbs (transform-only for 60fps GPU compositing) */}
      <motion.div
        className="absolute -top-20 -left-16 h-[280px] w-[280px] rounded-full blur-[85px] sm:-top-28 sm:-left-20 sm:h-[420px] sm:w-[420px] sm:blur-[110px] lg:-top-32 lg:-left-24 lg:h-[520px] lg:w-[520px] lg:blur-[120px] will-change-transform"
        style={{ backgroundColor: "var(--orb-primary)" }}
        animate={
          shouldReduceMotion
            ? { x: 0, y: 0, scale: 1 }
            : {
                x: [0, 45, -25, 0],
                y: [0, 30, -20, 0],
                scale: [1, 1.08, 0.96, 1],
              }
        }
        transition={
          shouldReduceMotion
            ? { duration: 0 }
            : {
                duration: 22,
                ease: "easeInOut",
                repeat: Infinity,
              }
        }
      />

      <motion.div
        className="absolute top-1/3 -right-20 h-[250px] w-[250px] rounded-full blur-[85px] sm:-right-24 sm:h-[380px] sm:w-[380px] sm:blur-[110px] lg:-right-28 lg:h-[460px] lg:w-[460px] lg:blur-[120px] will-change-transform"
        style={{ backgroundColor: "var(--orb-secondary)" }}
        animate={
          shouldReduceMotion
            ? { x: 0, y: 0, scale: 1 }
            : {
                x: [0, -40, 30, 0],
                y: [0, -35, 25, 0],
                scale: [1, 0.95, 1.06, 1],
              }
        }
        transition={
          shouldReduceMotion
            ? { duration: 0 }
            : {
                duration: 26,
                ease: "easeInOut",
                repeat: Infinity,
              }
        }
      />

      <motion.div
        className="absolute -bottom-24 left-1/4 h-[220px] w-[220px] rounded-full opacity-55 blur-[90px] sm:-bottom-32 sm:left-1/3 sm:h-[320px] sm:w-[320px] sm:blur-[115px] lg:-bottom-36 lg:h-[380px] lg:w-[380px] lg:blur-[130px] will-change-transform"
        style={{ backgroundColor: "var(--orb-primary)" }}
        animate={
          shouldReduceMotion
            ? { x: 0, y: 0, scale: 1 }
            : {
                x: [0, 28, -22, 0],
                y: [0, -24, 18, 0],
                scale: [1, 1.05, 0.97, 1],
              }
        }
        transition={
          shouldReduceMotion
            ? { duration: 0 }
            : {
                duration: 20,
                ease: "easeInOut",
                repeat: Infinity,
              }
        }
      />
    </div>
  );
}
