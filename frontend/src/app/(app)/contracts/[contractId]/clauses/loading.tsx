import Card from "@/components/Card";
import Skeleton from "@/components/Skeleton";

export default function ClausesLoading() {
  return (
    <div className="p-6">
      <Skeleton className="h-4 w-40" />
      <Skeleton className="mt-2 h-6 w-48" />
      <Skeleton className="mt-1 h-4 w-64" />

      <Card className="mt-4" padding="md">
        <div className="flex flex-wrap gap-10">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-8 w-24" />
          ))}
        </div>
      </Card>

      <Card className="mt-4" padding="sm">
        <div className="flex flex-wrap gap-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-6 w-20 rounded-full" />
          ))}
        </div>
      </Card>

      <Card className="mt-4" padding="none">
        <Skeleton className="h-11 w-full rounded-none" />
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="border-b border-neutral-100 px-6 py-4">
            <Skeleton className="h-5 w-32 rounded-full" />
            <Skeleton className="mt-2 h-12 w-full" />
          </div>
        ))}
      </Card>
    </div>
  );
}
