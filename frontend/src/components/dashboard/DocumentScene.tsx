"use client";

// A decorative, illustrative animation for the dashboard hero - it shows
// the product's document-analysis capability in the abstract. It never
// claims to represent any specific real contract, score, or finding.
export function DocumentScene() {
  return (
    <div className="relative mx-auto h-[420px] w-full max-w-[460px]" style={{ perspective: "1100px" }}>
      {/* Ambient glow layers */}
      <div
        className="pointer-events-none absolute left-1/2 top-1/2 h-[380px] w-[380px] -translate-x-1/2 -translate-y-1/2 rounded-full bg-primary-400/10 blur-3xl"
        aria-hidden="true"
      />
      <div
        className="pointer-events-none absolute right-0 top-0 h-[220px] w-[220px] rounded-full bg-primary-300/15 blur-3xl"
        aria-hidden="true"
      />

      {/* Orbit rings */}
      <div
        className="scene-orbit-cw pointer-events-none absolute left-1/2 top-1/2 h-[360px] w-[360px] rounded-full border border-primary-300/40"
        aria-hidden="true"
      />
      <div
        className="scene-orbit-ccw pointer-events-none absolute left-1/2 top-1/2 h-[300px] w-[300px] rounded-full border border-dashed border-primary-300/30"
        aria-hidden="true"
      />

      {/* Back paper */}
      <div
        className="scene-paper-back absolute left-1/2 top-1/2 w-[220px] rounded-sm border border-neutral-900/10 bg-[#fdfbf6] p-5 opacity-70 shadow-xl"
        style={{ minHeight: "300px" }}
        aria-hidden="true"
      >
        <div className="h-2 w-16 rounded bg-neutral-300" />
        <div className="mt-3 h-2 w-full rounded bg-neutral-200" />
        <div className="mt-1.5 h-2 w-full rounded bg-neutral-200" />
        <div className="mt-1.5 h-2 w-2/3 rounded bg-neutral-200" />
      </div>

      {/* Front paper - the main document mockup */}
      <div
        className="entrance-fade-scale absolute left-1/2 top-1/2 w-[240px] -translate-x-1/2 -translate-y-1/2 overflow-hidden rounded-sm border border-neutral-900/10 bg-[#fdfbf6] p-5 shadow-2xl"
        style={{ minHeight: "330px" }}
      >
        <div className="flex items-center justify-between text-[9px] font-semibold uppercase tracking-wide text-neutral-400">
          <span>Agreement</span>
          <span>Page 1</span>
        </div>
        <div className="mt-2 text-sm font-bold text-neutral-800" style={{ fontFamily: "Georgia, serif" }}>
          Service Agreement
        </div>
        <div className="mt-3 space-y-1.5">
          <div className="h-1.5 w-full rounded bg-neutral-200" />
          <div className="h-1.5 w-full rounded bg-neutral-200" />
          <div className="h-1.5 w-5/6 rounded bg-neutral-200" />
        </div>

        <div className="scene-highlight-pulse mt-3 rounded border-l-2 border-primary-500 bg-primary-100 px-2 py-1.5">
          <p className="text-[9px] font-bold uppercase tracking-wide text-primary-700">AI Finding</p>
          <p className="text-[10px] font-medium text-primary-800">Key clause identified</p>
        </div>

        <div className="mt-3 space-y-1.5">
          <div className="h-1.5 w-full rounded bg-neutral-200" />
          <div className="h-1.5 w-4/6 rounded bg-neutral-200" />
        </div>

        {/* Scan line */}
        <div
          className="scene-scan-line pointer-events-none absolute inset-x-[-8%] h-0.5 bg-gradient-to-r from-transparent via-primary-500 to-transparent"
          style={{ boxShadow: "0 0 14px rgba(1, 75, 198, 0.7)" }}
          aria-hidden="true"
        />
      </div>

      {/* Floating insight chips - illustrating the platform's range of
          capabilities, not any one specific result. */}
      <div
        className="entrance-fade-up absolute right-0 top-[8%] flex items-center gap-2 rounded-lg border border-neutral-200 bg-white/85 px-3 py-2 shadow-lg backdrop-blur-sm"
        style={{ animationDelay: "500ms" }}
      >
        <span className="h-2 w-2 shrink-0 rounded-full bg-primary-500" aria-hidden="true" />
        <div>
          <p className="text-xs font-bold text-neutral-900">Clause Intelligence</p>
          <p className="text-[10px] text-neutral-500">Every clause, understood</p>
        </div>
      </div>

      <div
        className="entrance-fade-up absolute bottom-[26%] left-[-4%] flex items-center gap-2 rounded-lg border border-neutral-200 bg-white/85 px-3 py-2 shadow-lg backdrop-blur-sm"
        style={{ animationDelay: "700ms" }}
      >
        <span className="h-2 w-2 shrink-0 rounded-full bg-warning-500" aria-hidden="true" />
        <div>
          <p className="text-xs font-bold text-neutral-900">Risk Detection</p>
          <p className="text-[10px] text-neutral-500">Nothing gets missed</p>
        </div>
      </div>

      <div
        className="entrance-fade-up absolute bottom-0 left-[8%] flex items-center gap-2 rounded-lg border border-neutral-200 bg-white/85 px-3 py-2 shadow-lg backdrop-blur-sm"
        style={{ animationDelay: "900ms" }}
      >
        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-success-100 text-[10px] font-bold text-success-700">
          AI
        </span>
        <div>
          <p className="text-xs font-bold text-neutral-900">Approval Workflow</p>
          <p className="text-[10px] text-neutral-500">Decide with confidence</p>
        </div>
      </div>
    </div>
  );
}
