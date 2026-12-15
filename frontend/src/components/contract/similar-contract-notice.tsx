"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Layers } from "lucide-react";
import Button from "@/components/Button";
import { attachAsVersion, getSimilarContract, type SimilarContract } from "@/lib/api/contracts";
import { ApiError } from "@/lib/api-client";

/**
 * Raised on a contract that reads like a later draft of another one.
 *
 * The checks before an upload cannot catch a draft that was renamed and
 * edited, so this asks once the contract has been read. Moving it is the
 * reader's decision -- it deletes this contract, and a wrong guess should
 * never do that on its own.
 */
export function SimilarContractNotice({
  contractId,
  versionCount,
}: {
  contractId: string;
  versionCount: number;
}) {
  const router = useRouter();
  const [similar, setSimilar] = useState<SimilarContract | null>(null);
  const [moving, setMoving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    // a contract that already has a history of its own is not a stray draft
    if (versionCount > 1) return;

    let current = true;
    getSimilarContract(contractId).then((found) => {
      if (current) setSimilar(found);
    });

    return () => {
      current = false;
    };
  }, [contractId, versionCount]);

  if (similar === null || dismissed) return null;

  function move() {
    if (similar === null) return;
    setMoving(true);
    setError(null);

    attachAsVersion(contractId, similar.contractId)
      .then(() => router.push(`/contracts/${similar.contractId}`))
      .catch((err) => {
        setError(err instanceof ApiError ? err.message : "Couldn't move it. Try again.");
        setMoving(false);
      });
  }

  return (
    <div className="mt-3 rounded-lg border border-primary/30 bg-accent/50 p-4">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent">
          <Layers className="h-4 w-4 text-primary" aria-hidden="true" />
        </span>

        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-foreground">
            This looks like a version of {similar.name}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            {similar.reason}. Filing it as version {similar.nextVersion} puts the drafts together
            so they can be compared. This contract is removed once it moves.
          </p>

          {error && (
            <p role="alert" className="mt-2 text-xs text-danger-700">
              {error}
            </p>
          )}

          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" onClick={move} isLoading={moving} disabled={moving}>
              Move it in as version {similar.nextVersion}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setDismissed(true)}
              disabled={moving}
            >
              Keep them separate
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
