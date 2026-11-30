import { EntryShell } from "@/components/EntryShell";

export default function EntryLayout({ children }: { children: React.ReactNode }) {
  return <EntryShell>{children}</EntryShell>;
}
