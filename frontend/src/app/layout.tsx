import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI Trader Dashboard",
  description: "Autonomous AI trading system dashboard",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
