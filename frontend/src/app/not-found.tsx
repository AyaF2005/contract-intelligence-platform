import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex flex-col items-center justify-center py-24 text-center">
      <h1 className="text-lg font-semibold text-neutral-900">Page not found</h1>
      <p className="mt-1 text-sm text-neutral-500 max-w-sm">
        The page you&apos;re looking for doesn&apos;t exist, or may have been moved.
      </p>
      <div className="mt-4">
        <Link
          href="/contracts"
          className="inline-flex items-center justify-center font-sans font-medium rounded-md transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2 bg-neutral-100 text-neutral-900 hover:bg-neutral-200 active:bg-neutral-300 text-sm px-4 py-2 gap-2"
        >
          Back to contracts
        </Link>
      </div>
    </div>
  );
}