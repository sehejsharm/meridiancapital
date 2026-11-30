import { EntryShell } from "@/components/EntryShell";
import { OwnerAccessProvider } from "@/components/OwnerAccess";

export default function EntryLayout({ children }: { children: React.ReactNode }) {
  // The password step-up prompt (adding an algorithm from the picker asks for it too).
  return (
    <OwnerAccessProvider>
      <EntryShell>{children}</EntryShell>
    </OwnerAccessProvider>
  );
}
