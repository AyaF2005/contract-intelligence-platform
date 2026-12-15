import Card from "@/components/Card";

export default function HealthScoreLoading() {
  return (
    <div
      className="animate-pulse p-6"
      aria-label="Loading health score"
    >
      <div className="h-4 w-32 rounded bg-neutral-200" />

      <div className="mt-5">
        <div className="h-6 w-56 rounded bg-neutral-200" />
        <div className="mt-2 h-4 w-72 rounded bg-neutral-100" />
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-[320px_1fr]">
        <Card padding="md">
          <div className="flex flex-col items-center">
            <div className="h-44 w-44 rounded-full bg-neutral-200" />
            <div className="mt-4 h-7 w-24 rounded-full bg-neutral-100" />
            <div className="mt-3 h-4 w-48 rounded bg-neutral-100" />
          </div>
        </Card>

        <Card padding="md">
          <div className="h-5 w-40 rounded bg-neutral-200" />
          <div className="mt-4 h-4 w-full rounded bg-neutral-100" />
          <div className="mt-2 h-4 w-4/5 rounded bg-neutral-100" />

          <div className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[0, 1, 2, 3].map(
              (item) => (
                <div
                  key={item}
                  className="h-20 rounded-lg bg-neutral-100"
                />
              )
            )}
          </div>
        </Card>
      </div>

      <Card
        className="mt-4"
        padding="md"
      >
        <div className="h-5 w-40 rounded bg-neutral-200" />

        <div className="mt-5 space-y-4">
          {[0, 1, 2].map(
            (item) => (
              <div
                key={item}
                className="h-20 rounded-lg bg-neutral-100"
              />
            )
          )}
        </div>
      </Card>
    </div>
  );
}