import Card from "@/components/Card";
import Skeleton from "@/components/Skeleton";

export default function ContractDetailLoading() {
  return (
    <div className="p-6">
      <Skeleton className="h-6 w-64" />

      <Card className="mt-4" padding="md">
        <dl className="grid grid-cols-2 gap-y-3 gap-x-6 text-sm">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i}>
              <Skeleton className="h-3 w-20" />
              <Skeleton className="mt-2 h-4 w-32" />
            </div>
          ))}
        </dl>
      </Card>

      <Card className="mt-4" padding="md">
        <Skeleton variant="rectangle" className="h-48" />
      </Card>
    </div>
  );
}