import Card from "@/components/Card";
import Skeleton from "@/components/Skeleton";

function StatCardSkeleton() {
  return (
    <Card padding="lg" className="flex items-center gap-4">
      <Skeleton variant="circle" />
      <div className="flex-1">
        <Skeleton className="h-6 w-12" />
        <Skeleton className="mt-2 h-4 w-24" />
      </div>
    </Card>
  );
}

function ListSkeleton() {
  return (
    <Card padding="none" className="divide-y divide-neutral-200">
      {Array.from({ length: 5 }).map((_, i) => (
        <div key={i} className="flex items-center gap-4 px-4 py-3.5">
          <Skeleton variant="circle" />
          <div className="min-w-0 flex-1">
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="mt-2 h-3 w-24" />
          </div>
          <Skeleton variant="rectangle" className="h-6 w-20 shrink-0" />
        </div>
      ))}
    </Card>
  );
}

export default function DashboardLoading() {
  return (
    <div className="mx-auto w-full max-w-5xl px-6 py-8">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <Skeleton className="h-7 w-40" />
          <Skeleton className="mt-2 h-4 w-64" />
        </div>
      </header>

      <div className="mt-8 grid gap-4 grid-cols-2 lg:grid-cols-4">
        <StatCardSkeleton />
        <StatCardSkeleton />
        <StatCardSkeleton />
        <StatCardSkeleton />
      </div>

      <section className="mt-8">
        <Skeleton className="mb-3 h-5 w-36" />
        <ListSkeleton />
      </section>

      <section className="mt-8">
        <Skeleton className="mb-3 h-5 w-36" />
        <ListSkeleton />
      </section>
    </div>
  );
}