import React, { useRef, useState } from "react";
import { nextTabIndex } from "./tabsKeyboard";

export interface TabItem {
  id: string;
  label: string;
  content: React.ReactNode;
}

export interface TabsProps {
  tabs: TabItem[];
  defaultTab?: string;
  className?: string;
  ariaLabel?: string;
}

export function Tabs({ tabs, defaultTab, className = "", ariaLabel = "Configuration Options" }: TabsProps) {
  const [activeTab, setActiveTab] = useState(defaultTab || tabs[0]?.id);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  // If the tab set changed under us, fall back to the first tab so exactly
  // one tab stays selected and keyboard-reachable (roving tabindex).
  const effectiveActive = tabs.some((t) => t.id === activeTab) ? activeTab : tabs[0]?.id;
  const currentTab = tabs.find((t) => t.id === effectiveActive) || tabs[0];

  const onKeyDown = (event: React.KeyboardEvent, index: number) => {
    const next = nextTabIndex(event.key, index, tabs.length);
    if (next === null) return;
    event.preventDefault();
    setActiveTab(tabs[next].id);
    tabRefs.current[next]?.focus();
  };

  return (
    <div className={`space-y-4 ${className}`}>
      <div
        role="tablist"
        aria-label={ariaLabel}
        aria-orientation="horizontal"
        className="flex gap-2 border-b border-border-subtle"
      >
        {tabs.map((tab, index) => {
          const isSelected = tab.id === effectiveActive;
          return (
            <button
              key={tab.id}
              ref={(el) => { tabRefs.current[index] = el; }}
              type="button"
              role="tab"
              id={`tab-${tab.id}`}
              aria-controls={`panel-${tab.id}`}
              aria-selected={isSelected}
              tabIndex={isSelected ? 0 : -1}
              onClick={() => setActiveTab(tab.id)}
              onKeyDown={(event) => onKeyDown(event, index)}
              className={`border-b-2 px-4 py-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-signal-info ${
                isSelected
                  ? "border-signal-info text-sky-800"
                  : "border-transparent text-ink-400 hover:text-ink-200"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>
      {currentTab && (
        <div
          role="tabpanel"
          id={`panel-${currentTab.id}`}
          aria-labelledby={`tab-${currentTab.id}`}
          tabIndex={0}
          className="focus-visible:outline-none"
        >
          {currentTab.content}
        </div>
      )}
    </div>
  );
}
