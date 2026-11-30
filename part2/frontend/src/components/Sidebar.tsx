import { pages, type PageId } from "../routes";
import { Icon } from "./Icon";

export interface NavBadge {
  text: string;
  tone: "alert" | "caution" | "quiet";
  label: string;
}

export function Sidebar({ page, collapsed, askOpen, badges, onNavigate, onToggleCollapsed, onToggleAsk }: {
  page: PageId;
  collapsed: boolean;
  askOpen: boolean;
  badges: Partial<Record<PageId, NavBadge>>;
  onNavigate: (page: PageId) => void;
  onToggleCollapsed: () => void;
  onToggleAsk: () => void;
}) {
  return (
    <nav className={collapsed ? "sidebar collapsed" : "sidebar"} aria-label="Report pages">
      <a className="brand" href="#/today" onClick={(event) => { event.preventDefault(); onNavigate("today"); }}>
        <span className="brand-mark" aria-hidden="true">PF</span>
        <span className="brand-name">Peakfuel</span>
      </a>
      <ul className="nav-list">
        {pages.map((item) => {
          const badge = badges[item.id];
          return (
            <li key={item.id}>
              <a href={`#/${item.id}`} className="nav-link" aria-current={page === item.id ? "page" : undefined} title={collapsed ? item.label : undefined} onClick={(event) => { event.preventDefault(); onNavigate(item.id); }}>
                <Icon name={item.id} />
                <span className="nav-label">{item.label}</span>
                {badge && <span className={`nav-badge badge-${badge.tone}`} aria-label={badge.label} title={badge.label}>{badge.text}</span>}
              </a>
            </li>
          );
        })}
      </ul>
      <div className="sidebar-foot">
        <button type="button" className={askOpen ? "ask-trigger active" : "ask-trigger"} aria-expanded={askOpen} aria-controls="ask-panel" onClick={onToggleAsk} title="Ask a question (press /)">
          <Icon name="ask" />
          <span className="nav-label">Ask a question</span>
          <kbd className="nav-label" aria-hidden="true">/</kbd>
        </button>
        <button type="button" className="collapse-toggle" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-pressed={collapsed} onClick={onToggleCollapsed}>
          <Icon name="collapse" />
          <span className="nav-label">Collapse</span>
        </button>
      </div>
    </nav>
  );
}
