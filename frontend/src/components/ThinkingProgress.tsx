"use client";

import { useState, useEffect, useRef } from "react";
import { ChevronDown, ChevronUp, Brain } from "lucide-react";

interface ThinkingProgressProps {
  steps: string[];
  isActive: boolean;
}

export default function ThinkingProgress({ steps, isActive }: ThinkingProgressProps) {
  const [expanded, setExpanded] = useState(true);
  const scrollRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to newest step
  useEffect(() => {
    if (scrollRef.current && expanded) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [steps, expanded]);

  if (!isActive && steps.length === 0) return null;

  return (
    <div className="bg-surface rounded-lg border border-indigo-500/30 overflow-hidden transition-all duration-300">
      {/* Header — always visible */}
      <button
        onClick={() => setExpanded((v) => !v)}
        className="w-full px-4 py-2.5 flex items-center justify-between text-left
                   hover:bg-surface-alt/50 transition-colors"
      >
        <div className="flex items-center gap-2">
          <Brain className="w-4 h-4 text-indigo-400" />
          <span className="text-sm font-medium text-indigo-300">
            {isActive ? "Thinking…" : "Thought process"}
          </span>
          {isActive && <ThinkingDots />}
        </div>
        {expanded ? (
          <ChevronUp className="w-4 h-4 text-[var(--text-dim)]" />
        ) : (
          <ChevronDown className="w-4 h-4 text-[var(--text-dim)]" />
        )}
      </button>

      {/* Steps — collapsible */}
      {expanded && (
        <div
          ref={scrollRef}
          className="px-4 pb-3 max-h-48 overflow-y-auto border-t border-border/50"
        >
          <ul className="space-y-1 pt-2">
            {steps.map((step, i) => {
              const isLatest = i === steps.length - 1 && isActive;
              return (
                <li key={i} className="flex items-start gap-2 text-xs leading-relaxed">
                  <span
                    className={`mt-1 block h-1.5 w-1.5 rounded-full flex-shrink-0 ${
                      isLatest
                        ? "bg-indigo-400 animate-pulse"
                        : "bg-[var(--text-dim)]"
                    }`}
                  />
                  <span
                    className={
                      isLatest ? "text-indigo-300" : "text-[var(--text-dim)]"
                    }
                  >
                    {step}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}

/** Animated three-dot indicator */
function ThinkingDots() {
  return (
    <span className="inline-flex items-center gap-0.5 ml-1" aria-hidden>
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="block w-1 h-1 rounded-full bg-indigo-400"
          style={{
            animation: "thinking-bounce 1.2s ease-in-out infinite",
            animationDelay: `${i * 0.15}s`,
          }}
        />
      ))}
      <style jsx>{`
        @keyframes thinking-bounce {
          0%,
          60%,
          100% {
            opacity: 0.3;
            transform: scale(0.8);
          }
          30% {
            opacity: 1;
            transform: scale(1.2);
          }
        }
      `}</style>
    </span>
  );
}
