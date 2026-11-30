import { AppShell } from "@/components/AppShell";
import { OwnerAccessProvider } from "@/components/OwnerAccess";
import { PresentationProvider } from "@/components/Presentation";
import { SecuritySetupNotice } from "@/components/SecuritySetupNotice";
import { LiveProvider } from "@/lib/LiveContext";

export default function DeskLayout({ children }: { children: React.ReactNode }) {
  return (
    <LiveProvider>
      <PresentationProvider>
        <OwnerAccessProvider>
          <AppShell>
            <SecuritySetupNotice />
            {children}
          </AppShell>
        </OwnerAccessProvider>
      </PresentationProvider>
    </LiveProvider>
  );
}
