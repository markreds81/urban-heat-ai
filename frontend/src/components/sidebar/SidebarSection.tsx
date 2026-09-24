import type { ReactNode } from 'react'

interface SidebarSectionProps {
  title: string
  children: ReactNode
}

/** Titled block of the sidebar. */
export function SidebarSection({ title, children }: SidebarSectionProps) {
  return (
    <section className="sidebar-section">
      <h2 className="sidebar-section__title">{title}</h2>
      {children}
    </section>
  )
}
