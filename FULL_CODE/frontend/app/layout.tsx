import type { Metadata, Viewport } from 'next'
import { AuthProvider } from '@/lib/auth-context'
import './globals.css'

export const metadata: Metadata = {
  title: {
    default: 'Voice-of-Store Intelligence Engine',
    template: '%s · Voice-of-Store',
  },
  description:
    'Saffron Retail Group store operations intelligence: causal emerging alerts, owner routing, regional briefs and validated model performance. Built by Team Zeail for ZENITH ’26.',
  icons: { icon: '/icon.svg' },
}

export const viewport: Viewport = {
  colorScheme: 'light',
  themeColor: '#F8FAFC',
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode
}>) {
  return (
    <html lang="en" className="bg-background">
      <body className="font-sans antialiased">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  )
}
