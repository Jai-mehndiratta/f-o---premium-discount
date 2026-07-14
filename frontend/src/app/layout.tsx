import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "F&O Premium & Discount Analytics",
  description: "Live real-time Future Premium and Discount Percentages for Indian F&O Stocks.",
  icons: {
    icon: [
      {
        url: "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><defs><linearGradient id='g' x1='0' y1='0' x2='0' y2='1'><stop offset='0%' stop-color='%2334d399'/><stop offset='100%' stop-color='%2306b6d4'/></linearGradient></defs><rect width='32' height='32' rx='6' fill='%23070a14'/><polyline points='4,24 12,18 18,22 24,12 28,8' fill='none' stroke='url(%23g)' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/><circle cx='4' cy='24' r='1.5' fill='%2334d399'/><circle cx='12' cy='18' r='1.5' fill='%2334d399'/><circle cx='18' cy='22' r='1.5' fill='%2334d399'/><circle cx='24' cy='12' r='1.5' fill='%2306b6d4'/><circle cx='28' cy='8' r='1.5' fill='%2306b6d4'/></svg>",
        type: "image/svg+xml",
      },
    ],
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
