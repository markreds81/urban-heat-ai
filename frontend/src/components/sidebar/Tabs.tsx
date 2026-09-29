import type { KeyboardEvent, ReactNode } from 'react'

/**
 * Accessible tab header + panel pair, following the WAI-ARIA APG tabs
 * pattern (roving tabindex, arrow-key navigation, `aria-selected`/
 * `aria-controls`). Panels stay mounted (hidden via the `hidden` attribute,
 * not unmounted) so switching tabs never loses component state (expanded
 * sections, in-progress form fields) and never re-triggers data loading.
 */

export interface TabDefinition {
  id: string
  label: string
}

interface TabListProps {
  tabs: TabDefinition[]
  activeTabId: string
  onActiveTabChange: (id: string) => void
}

export function TabList({ tabs, activeTabId, onActiveTabChange }: TabListProps) {
  const activeIndex = Math.max(
    0,
    tabs.findIndex((tab) => tab.id === activeTabId),
  )

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') {
      return
    }
    event.preventDefault()
    const direction = event.key === 'ArrowRight' ? 1 : -1
    const nextTab = tabs[(activeIndex + direction + tabs.length) % tabs.length]
    if (!nextTab) {
      return
    }
    onActiveTabChange(nextTab.id)
    const container = event.currentTarget
    requestAnimationFrame(() => {
      container.querySelector<HTMLButtonElement>(`#tab-${nextTab.id}`)?.focus()
    })
  }

  return (
    <div className="tabs" role="tablist" aria-label="Sidebar sections" onKeyDown={handleKeyDown}>
      {tabs.map((tab) => {
        const isActive = tab.id === activeTabId
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            id={`tab-${tab.id}`}
            aria-controls={`tabpanel-${tab.id}`}
            aria-selected={isActive}
            tabIndex={isActive ? 0 : -1}
            className={`tabs__tab${isActive ? ' tabs__tab--active' : ''}`}
            onClick={() => onActiveTabChange(tab.id)}
          >
            {tab.label}
          </button>
        )
      })}
    </div>
  )
}

interface TabPanelProps {
  id: string
  isActive: boolean
  children: ReactNode
}

export function TabPanel({ id, isActive, children }: TabPanelProps) {
  return (
    <div role="tabpanel" id={`tabpanel-${id}`} aria-labelledby={`tab-${id}`} hidden={!isActive} className="tabs__panel">
      {children}
    </div>
  )
}
