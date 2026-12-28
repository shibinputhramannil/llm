import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "KeralaAgent",
  description: "Malayalam-first voice assistant",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="ml">
      <body>{children}</body>
    </html>
  );
}
