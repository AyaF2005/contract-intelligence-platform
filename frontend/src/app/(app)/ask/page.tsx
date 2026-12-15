import { Suspense } from "react";
import { AskPanel } from "@/components/ask/ask-panel";

export default function AskPage() {
  return (
    <div className="mx-auto flex h-full w-full max-w-[110rem] flex-col px-4 py-2 lg:min-h-0">
      {/* AskPanel reads the contract from the query string */}
      <Suspense>
        <AskPanel />
      </Suspense>
    </div>
  );
}
