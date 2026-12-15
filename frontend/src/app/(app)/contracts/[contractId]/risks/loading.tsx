import Card from "@/components/Card";
import Skeleton from "@/components/Skeleton";

export default function RiskDetectionLoading() {
  return (
    <div className="p-6">
      <Skeleton className="h-4 w-40" />
      <Skeleton className="mt-2 h-6 w-48" />
      <Skeleton className="mt-1 h-4 w-64" />

      <Card className="mt-4" padding="md">
        <div className="flex flex-wrap gap-10">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-8 w-24" />
          ))}
        </div>
      </Card>

      <Card className="mt-4" padding="sm">
        <Skeleton className="h-8 w-full" />
      </Card>

      <Card className="mt-4" padding="md">
        <Skeleton variant="rectangle" className="h-48" />
      </Card>
    </div>
  );
}