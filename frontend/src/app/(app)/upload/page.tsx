import { UploadPanel } from "@/components/contract/upload-panel";
import { FeatureCards } from "@/components/contract/feature-cards";
import { APP_NAME } from "@/lib/site-config";

export default function UploadPage() {
  return (
    <>
      <div className="mx-auto w-full max-w-3xl px-6 py-8">
        <header className="relative overflow-hidden rounded-3xl border border-primary/15 bg-gradient-to-br from-primary-700 via-primary-600 to-primary-500 px-6 py-12 text-center shadow-lg">
          <div className="absolute inset-0 bg-[radial-gradient(circle_at_20%_20%,rgba(255,255,255,0.15),transparent_50%)]" />
          <h1 className="relative text-4xl font-bold tracking-tight text-white text-balance">
            Upload Documents
          </h1>
          <p className="relative mx-auto mt-3 max-w-xl text-base leading-relaxed text-primary-50 text-pretty">
            {APP_NAME} processes PDF legal documents with advanced semantic
            recognition.
          </p>
        </header>

        <div className="mt-8 flex flex-col gap-10">
          <UploadPanel />
          <FeatureCards />
        </div>
      </div>
    </>
  );
}
