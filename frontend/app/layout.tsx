import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "M.A.R.S. | Personal Intelligence System",
  description: "A private workspace for thinking, research, and building.",
};

const themeBootstrap = `(() => { try { const savedTheme = localStorage.getItem("mars.theme.v1"); if (savedTheme === "light" || savedTheme === "dark") document.documentElement.dataset.theme = savedTheme; } catch (_) {} })();`;

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeBootstrap }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
