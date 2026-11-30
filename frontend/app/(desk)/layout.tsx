import { AppShell } from "@/components/AppShell";
import { PresentationProvider } from "@/components/Presentation";
import { SecuritySetupNotice } from "@/components/SecuritySetupNotice";
import { LiveProvider } from "@/lib/LiveContext";

export default function DeskLayout({ children }: { children: React.ReactNode }) {
  return (
    <LiveProvider>
      <PresentationProvider>
        <AppShell>
          <SecuritySetupNotice />
          {children}
        </AppShell>
      </PresentationProvider>
    </LiveProvider>
  );
}
