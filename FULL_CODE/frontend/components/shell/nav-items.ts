import {
  BellRing,
  FileText,
  FlaskConical,
  GitFork,
  LayoutDashboard,
  MessageSquarePlus,
  SearchCheck,
  type LucideIcon,
} from 'lucide-react'

export interface NavItem {
  href: string
  label: string
  icon: LucideIcon
}

export const PRIMARY_NAV: NavItem[] = [
  { href: '/overview', label: 'Overview', icon: LayoutDashboard },
  { href: '/emerging-issues', label: 'Emerging Issues', icon: BellRing },
  { href: '/feedback', label: 'Feedback Explorer', icon: SearchCheck },
  { href: '/owner-routing', label: 'Owner Routing', icon: GitFork },
  { href: '/regional-briefs', label: 'Weekly Briefs', icon: FileText },
  { href: '/model-performance', label: 'Model Performance', icon: FlaskConical },
]

export const SUBMIT_NAV: NavItem = { href: '/submit-feedback', label: 'Submit Feedback', icon: MessageSquarePlus }

export const NAV_ITEMS: NavItem[] = [...PRIMARY_NAV, SUBMIT_NAV]

export const isActivePath = (pathname: string, href: string) => pathname === href || pathname.startsWith(`${href}/`)
