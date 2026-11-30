import { Button } from "@/components/ui/button";

export function App() {
  return (
    <main className="mx-auto max-w-3xl space-y-4 p-8">
      <h1 className="text-3xl font-semibold">Club Console</h1>
      <p>Application scaffold. Product features are not configured.</p>
      <Button disabled>Not configured</Button>
      <p>
        <a
          className="underline"
          href={`${import.meta.env.BASE_URL}third-party/THIRD_PARTY_NOTICES.txt`}
        >
          Third-party notices
        </a>
      </p>
    </main>
  );
}
