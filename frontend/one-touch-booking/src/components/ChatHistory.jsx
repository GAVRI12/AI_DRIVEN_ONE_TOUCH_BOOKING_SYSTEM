import { useEffect, useState, useCallback, useRef, useLayoutEffect } from "react";
import { createPortal } from "react-dom";
import { API_BASE, newSessionId, setSessionId } from "../hooks/useChatbot.js";

const LS_KEY = "historyWidthPx";
const LS_COLLAPSED = "historyCollapsed";
const MIN_W = 220;
const MAX_W = 600;
const SNAP_PX = 16;      // snap threshold for min/max
const OPEN_FROM_EDGE = 40; // how far to drag from collapsed to auto-expand

function KebabPortalMenu({ anchorEl, onRename, onShare, onDelete, onClose }) {
  const [pos, setPos] = useState({ top: 0, left: 0, width: 0 });

  useLayoutEffect(() => {
    if (!anchorEl) return;
    const rect = anchorEl.getBoundingClientRect();
    // place the menu just under the button, right-aligned
    setPos({ top: rect.bottom + 6, left: rect.right, width: rect.width });
  }, [anchorEl]);

  // Close if we resize (layout may shift)
  useEffect(() => {
    const onResize = () => onClose?.();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [onClose]);

  const menu = (
    <div
      role="menu"
      className="kebab-portal-menu"
      onMouseDown={(e) => e.stopPropagation()}
      style={{
        position: "fixed",
        top: pos.top,
        left: pos.left,
        transform: "translateX(-100%)", // right align to the button
        zIndex: 99999
      }}
    >
      <button role="menuitem" className="kebab-item" onClick={onRename}>Rename</button>
      <button role="menuitem" className="kebab-item" onClick={onShare}>Share</button>
      <button role="menuitem" className="kebab-item danger" onClick={onDelete}>Delete</button>
    </div>
  );

  return createPortal(menu, document.body);
}


export default function ChatHistory() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [sessions, setSessions] = useState([]);
  const [activeId, setActiveId] = useState(() => localStorage.getItem("session_id") || "");

  const [openMenuId, setOpenMenuId] = useState(null);
  const [menuAnchorEl, setMenuAnchorEl] = useState(null);
  const popRef = useRef(null);

  // width + collapsed
  const [width, setWidth] = useState(() => {
    const saved = parseInt(localStorage.getItem(LS_KEY) || "", 10);
    return Number.isFinite(saved) ? Math.min(MAX_W, Math.max(MIN_W, saved)) : 280;
  });
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(LS_COLLAPSED) === "1");

  // drag state
  const dragRef = useRef({
    dragging: false,
    startX: 0,
    startW: 0,
    fromCollapsed: false,
    handle: null,
  });

  const beginDrag = (clientX) => {
    dragRef.current.dragging = true;
    dragRef.current.startX = clientX;
    dragRef.current.fromCollapsed = collapsed;

    if (collapsed) {
      // start from a thin edge, allow pull to open
      dragRef.current.startW = 0;
      setWidth(MIN_W); // show something while dragging
      setCollapsed(false);
      localStorage.setItem(LS_COLLAPSED, "0");
    } else {
      dragRef.current.startW = width;
    }
    document.body.classList.add("is-resizing");
  };

  const endDrag = () => {
    if (!dragRef.current.dragging) return;
    dragRef.current.dragging = false;
    document.body.classList.remove("is-resizing");

    // snap to min / collapse or max on release
    if (!collapsed) {
      if (width <= MIN_W + SNAP_PX) {
        setCollapsed(true);
        localStorage.setItem(LS_COLLAPSED, "1");
      } else if (width >= MAX_W - SNAP_PX) {
        setWidth(MAX_W);
        localStorage.setItem(LS_KEY, String(MAX_W));
      } else {
        localStorage.setItem(LS_KEY, String(width));
      }
    }

    // return focus to the handle for a11y
    dragRef.current?.handle?.focus?.();
  };

  const onMouseMove = (e) => {
    if (!dragRef.current.dragging) return;

    // compute proposed width
    const dx = e.clientX - dragRef.current.startX;
    let next = dragRef.current.startW + dx;

    if (dragRef.current.fromCollapsed) {
      // pulling from collapsed: require some horizontal intent before opening fully
      if (dx < OPEN_FROM_EDGE) {
        // keep near-min width while user hasn’t dragged far enough
        next = Math.max(0, dx);
      }
    }

    // bounds
    next = Math.min(MAX_W, Math.max(0, next));
    // if user pushes fully left, treat as collapse (0)
    if (next <= SNAP_PX) {
      setCollapsed(true);
      localStorage.setItem(LS_COLLAPSED, "1");
      setWidth(MIN_W); // store a default for when reopening
      return;
    } else {
      if (collapsed) {
        setCollapsed(false);
        localStorage.setItem(LS_COLLAPSED, "0");
      }
    }
    setWidth(Math.max(MIN_W, next));
  };

  useEffect(() => {
    const mm = (e) => onMouseMove(e);
    const mu = () => endDrag();
    window.addEventListener("mousemove", mm);
    window.addEventListener("mouseup", mu);
    return () => {
      window.removeEventListener("mousemove", mm);
      window.removeEventListener("mouseup", mu);
    };
  }, [width, collapsed]);

  const handleDoubleClick = () => {
    // If expanded: toggle between min<->max
    if (!collapsed) {
      const next = width < (MIN_W + MAX_W) / 2 ? MAX_W : MIN_W;
      setWidth(next);
      localStorage.setItem(LS_KEY, String(next));
    } else {
      // if collapsed: expand to last width (or MIN_W)
      const last = parseInt(localStorage.getItem(LS_KEY) || "280", 10);
      const next = Number.isFinite(last) ? Math.min(MAX_W, Math.max(MIN_W, last)) : MIN_W;
      setCollapsed(false);
      localStorage.setItem(LS_COLLAPSED, "0");
      setWidth(next);
    }
  };

  const toggleCollapsed = () => {
    const next = !collapsed;
    setCollapsed(next);
    localStorage.setItem(LS_COLLAPSED, next ? "1" : "0");
  };

  // KB: Ctrl/Cmd+B toggle; arrows resize; Enter/Space double-click behavior
  useEffect(() => {
    const onKey = (e) => {
      const mod = e.ctrlKey || e.metaKey;
      if (mod && (e.key === "b" || e.key === "B")) {
        e.preventDefault();
        toggleCollapsed();
        return;
      }
      if (document.activeElement === dragRef.current.handle) {
        if (e.key === "ArrowRight") {
          const next = Math.min(MAX_W, (collapsed ? MIN_W : width) + 20);
          setCollapsed(false);
          localStorage.setItem(LS_COLLAPSED, "0");
          setWidth(next);
          localStorage.setItem(LS_KEY, String(next));
        } else if (e.key === "ArrowLeft") {
          if (width - 20 <= MIN_W) {
            setCollapsed(true);
            localStorage.setItem(LS_COLLAPSED, "1");
          } else {
            const next = Math.max(MIN_W, width - 20);
            setWidth(next);
            localStorage.setItem(LS_KEY, String(next));
          }
        } else if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          handleDoubleClick();
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [collapsed, width]);

  // ===== data fetch / glue (unchanged) =====
  const fetchAll = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const url = `${API_BASE}/chat/all_chat?limit_per_session=50&offset=0&summarize=true`;
      const res = await fetch(url);
      if (!res.ok) throw new Error(`Request failed: ${res.status}`);
      const data = await res.json();
      const list = Array.isArray(data?.sessions) ? data.sessions : [];
      const withLatest = list.map((s) => {
        const times = Array.isArray(s.items)
          ? s.items
            .map((it) => Date.parse(it?.ts || "") || NaN)
            .filter((n) => Number.isFinite(n))
          : [];
        const latestFromItems = times.length ? Math.max(...times) : NaN;
        const fallback = Date.parse(s?.created_at || "") || 0;
        const latest = Number.isFinite(latestFromItems) ? latestFromItems : fallback;
        return { ...s, __latestTs: latest };
      });
      withLatest.sort((a, b) => b.__latestTs - a.__latestTs);
      setSessions(withLatest);
    } catch (e) {
      setError(e?.message || "Failed to load chat history.");
      setSessions([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      await fetchAll();
      if (cancelled) return;
    })();
    return () => {
      cancelled = true;
    };
  }, [fetchAll]);

  useEffect(() => {
    const onSwitched = (e) =>
      setActiveId(e?.detail || localStorage.getItem("session_id") || "");
    window.addEventListener("session:changed", onSwitched);
    return () => window.removeEventListener("session:changed", onSwitched);
  }, []);

  useEffect(() => {
    // Close menu on outside click/tap anywhere (including inside the sidebar).
    const onGlobalPointerDown = (e) => {
      if (!openMenuId) return;
      const inMenu = e.target?.closest?.(".kebab-portal-menu");
      const onKebabBtn = e.target?.closest?.(".kebab-btn");
      if (inMenu || onKebabBtn) return; // don't close if interacting with the menu or its trigger
      setOpenMenuId(null);
      setMenuAnchorEl(null);
    };

    const onEsc = (e) => {
      if (e.key === "Escape") {
        setOpenMenuId(null);
        setMenuAnchorEl(null);
      }
    };

    const close = () => {
      if (openMenuId) {
        setOpenMenuId(null);
        setMenuAnchorEl(null);
      }
    };

    // Capture phase so we see the event even if something stops propagation later.
    document.addEventListener("pointerdown", onGlobalPointerDown, { capture: true });
    document.addEventListener("keydown", onEsc);

    // Close on any scrolling anywhere, wheel, resize, or when window loses focus.
    const list = popRef.current?.querySelector(".history-list");
    list?.addEventListener("scroll", close);
    window.addEventListener("scroll", close, true);
    window.addEventListener("wheel", close, { passive: true, capture: true });
    window.addEventListener("resize", close);
    window.addEventListener("blur", close);

    return () => {
      document.removeEventListener("pointerdown", onGlobalPointerDown, { capture: true });
      document.removeEventListener("keydown", onEsc);
      list?.removeEventListener("scroll", close);
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("wheel", close, { capture: true });
      window.removeEventListener("resize", close);
      window.removeEventListener("blur", close);
    };
  }, [openMenuId]);

  const handleSelect = (s) => {
    if (openMenuId) return;
    setActiveId(s.session_id);
    setSessionId(s.session_id);
    window.dispatchEvent(
      new CustomEvent("history:load", { detail: { session_id: s.session_id, items: s.items || [] } })
    );
  };

  const handleNewChat = async () => {
    const id = newSessionId();
    setSessionId(id);
    try {
      await fetch(`${API_BASE}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ input: "__init__", session_id: id }),
      });
    } catch { }
    fetchAll();
    window.dispatchEvent(new CustomEvent("history:load", { detail: { session_id: id, items: [] } }));
    setActiveId(id);
  };

  const confirmDelete = async (s) => {
    if (!window.confirm("Delete this conversation? This cannot be undone.")) return;
    setSessions((prev) => prev.filter((x) => x.session_id !== s.session_id));
    setOpenMenuId(null);
    try {
      let res = await fetch(`${API_BASE}/chat/session/${s.session_id}`, { method: "DELETE" });
      if (!res.ok) {
        await fetch(`${API_BASE}/chat/delete`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: s.session_id }),
        });
      }
    } catch { }
  };

  const doRename = async (s) => {
    const current = s?.heading || "Session";
    const name = window.prompt("Rename conversation:", current);
    if (!name || name.trim() === current) return setOpenMenuId(null);
    const heading = name.trim();
    setSessions((prev) => prev.map((x) => (x.session_id === s.session_id ? { ...x, heading } : x)));
    setOpenMenuId(null);
    try {
      let res = await fetch(`${API_BASE}/chat/session/${s.session_id}/rename`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ heading }),
      });
      if (!res.ok) {
        await fetch(`${API_BASE}/chat/rename`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: s.session_id, heading }),
        });
      }
    } catch { }
  };

  const doShare = async (s) => {
    const shareUrl = `${window.location.origin}/?session_id=${encodeURIComponent(s.session_id)}`;
    try {
      await navigator.clipboard.writeText(shareUrl);
      alert("Share link copied to clipboard!");
    } catch {
      window.prompt("Copy this link:", shareUrl);
    }
    setOpenMenuId(null);
  };

  return (
    <div className={`history-wrap ${collapsed ? "is-collapsed" : ""}`} style={{ width: collapsed ? 0 : width }}>
      {/* Sidebar */}
      <aside
        className="history border-end bg-white"
        aria-label="Chat history"
        ref={popRef}
        style={{ width: collapsed ? 0 : width }}
        aria-hidden={collapsed ? "true" : "false"}
      >
        {/* Header */}
        <div className="history-head d-flex align-items-center border-bottom pb-2 mb-2">
          <div className="history-title text-uppercase fw-semibold small me-2">Chat history</div>
          <div className="ms-auto d-flex gap-2">
            <button
              className="btn btn-outline-primary btn-sm"
              title="New chat"
              aria-label="New chat"
              onClick={handleNewChat}
            >
              + New
            </button>
            <button
              className="btn btn-outline-secondary btn-sm history-toggle-btn"
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              title={collapsed ? "Expand sidebar (Ctrl/Cmd+B)" : "Collapse sidebar (Ctrl/Cmd+B)"}
              onClick={toggleCollapsed}
            >
              {collapsed ? "»" : "«"}
            </button>
          </div>
        </div>

        {/* List */}
        <nav className="history-list list-group list-group-flush" role="navigation" aria-label="Previous conversations">
          {loading && (
            <div className="list-group-item d-flex align-items-center gap-2" aria-busy="true">
              <span className="spinner-border spinner-border-sm" role="status" aria-hidden="true" />
              <span>Loading…</span>
            </div>
          )}
          {!loading && error && (
            <div className="list-group-item text-danger" role="status">
              {error}
            </div>
          )}
          {!loading && !error && sessions.length === 0 && (
            <div className="list-group-item text-muted" role="status">
              No conversations yet.
            </div>
          )}

          {!loading &&
            !error &&
            sessions.length > 0 &&
            sessions.map((s) => {
              const icon = s?.heading_icon || "💬";
              const title = s?.heading || "Session";
              const MAX_CHARS = 28;
              const displayTitle =
                typeof title === "string" && title.length > MAX_CHARS
                  ? title.slice(0, MAX_CHARS).trimEnd() + "…"
                  : title;
              const when = s.__latestTs
                ? new Date(s.__latestTs).toLocaleDateString(undefined, { month: "short", day: "numeric" })
                : s?.created_at
                  ? new Date(s.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })
                  : "";
              const isActive = activeId === s.session_id;
              const isOpen = openMenuId === s.session_id;

              return (
                <div
                  key={s.session_id}
                  className={
                    "history-item list-group-item d-flex align-items-center justify-content-between " +
                    (isActive ? "is-active border-primary" : "")
                  }
                  role="button"
                  tabIndex={0}
                  title={when || undefined}
                  onClick={() => handleSelect(s)}
                  onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && handleSelect(s)}
                >
                  <div className="row-left d-flex align-items-center gap-2 flex-grow-1">
                    <span aria-hidden>{icon}</span>
                    <span className="row-title text-truncate" title={title}>
                      {displayTitle}
                    </span>
                  </div>

                  <div className="row-right position-relative ms-2">
                    {when && <span className="history-sub text-muted small">{when}</span>}
                    <button
                      className="kebab-btn btn btn-outline-secondary btn-sm"
                      title="More"
                      aria-haspopup="menu"
                      aria-expanded={isOpen}
                      onClick={(e) => {
                        e.stopPropagation();
                        if (isOpen) {
                          setOpenMenuId(null);
                          setMenuAnchorEl(null);
                        } else {
                          setOpenMenuId(s.session_id);
                          setMenuAnchorEl(e.currentTarget);
                        }
                      }}
                    >
                      ⋯
                    </button>
                    {isOpen && (
                       <KebabPortalMenu
                         anchorEl={menuAnchorEl}
                         onRename={(e) => { e?.stopPropagation?.(); doRename(s); }}
                         onShare={(e) => { e?.stopPropagation?.(); doShare(s); }}
                         onDelete={(e) => { e?.stopPropagation?.(); confirmDelete(s); }}
                         onClose={() => { setOpenMenuId(null); setMenuAnchorEl(null); }}
                       />
                     )}
                  </div>
                </div>
              );
            })}
        </nav>
      </aside>

      {/* Resizer: always present at the left edge, even when collapsed */}
      <div
        className="history-resizer"
        role="separator"
        aria-orientation="vertical"
        tabIndex={0}
        title={
          collapsed
            ? "Drag right to expand (double-click to expand; Ctrl/Cmd+B to toggle)"
            : "Drag to resize (double-click to min/max; Ctrl/Cmd+B to collapse)"
        }
        ref={(el) => (dragRef.current.handle = el)}
        onMouseDown={(e) => beginDrag(e.clientX)}
        onDoubleClick={handleDoubleClick}
      />

      {/* Optional expand button for mouse users */}
      {collapsed && (
        <button
          className="history-fab btn btn-light btn-sm"
          aria-label="Expand sidebar"
          title="Expand sidebar (Ctrl/Cmd+B)"
          onClick={toggleCollapsed}
        >
          »
        </button>
      )}
    </div>
  );
}
