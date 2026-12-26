import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "@/hooks/useAuth";
import { AppShell } from "@/components/AppShell";

export const metadata: Metadata = {
  title: "AgentShield — AI Agent Security & Governance Control Plane",
  description:
    "Precision AI Agent Security, Governance, Evaluation & Observability Platform.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-[#faf7f0] text-[#1c2425] antialiased">
        <AuthProvider>
          <AppShell>{children}</AppShell>
        </AuthProvider>
      </body>
    </html>
  );
}
