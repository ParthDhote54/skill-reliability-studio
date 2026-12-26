import { lazy, Suspense, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  Link,
  NavLink,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  Activity,
  ArrowLeft,
  BookOpen,
  ChevronRight,
  CircleDot,
  Database,
  FlaskConical,
  Gauge,
  LayoutDashboard,
  ListChecks,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Sun,
  Terminal,
  X,
} from "lucide-react";
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "./style.css";
import { Brand, Dialog, State } from "./ui";
import { Landing, Overview } from "./overview";
import { ApiError, hostedApi, useSummary } from "./data";

const Playground = lazy(() => import("./playground"));
const Explorer = lazy(() => import("./explorer"));
const Errors = lazy(() => import("./errors"));
const Experiments = lazy(() => import("./experiments"));
const Review = lazy(() => import("./review"));
const Performance = lazy(() => import("./performance"));
const Docs = lazy(() => import("./docs"));
const navigation = [
  { name: "Overview", path: "/studio", icon: LayoutDashboard },
  { name: "Extraction Playground", path: "/studio/extract", icon: Terminal },
  { name: "Dataset Explorer", path: "/studio/datasets", icon: Database },
  { name: "Error Analysis", path: "/studio/errors", icon: Activity },
  { name: "Experiment Lab", path: "/studio/experiments", icon: FlaskConical },
  { name: "Human Review", path: "/studio/review", icon: ListChecks },
  { name: "Performance", path: "/studio/performance", icon: Gauge },
  { name: "Documentation", path: "/studio/docs", icon: BookOpen },
];
function Theme() {
  const [dark, setDark] = useState(
    () => localStorage.getItem("studio-theme") === "dark",
  );
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.setItem("studio-theme", dark ? "dark" : "light");
  }, [dark]);
  return (
    <button
      className="icon-btn"
      aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
      onClick={() => setDark(!dark)}
    >
      {dark ? <Sun size={18} /> : <Moon size={18} />}
    </button>
  );
}
function Shell() {
  const [collapsed, setCollapsed] = useState(
    () => localStorage.getItem("studio-sidebar") === "closed",
  );
  const [mobile, setMobile] = useState(false);
  const [palette, setPalette] = useState(false);
  const [filter, setFilter] = useState("");
  const location = useLocation();
  const navigate = useNavigate();
  const summary = useSummary();
  const current =
    navigation.find((n) => n.path === location.pathname)?.name ?? "Workspace";
  const matches = navigation.filter((n) =>
    n.name.toLowerCase().includes(filter.toLowerCase()),
  );
  const openPalette = () => {
    setFilter("");
    setPalette(true);
  };
  useEffect(() => {
    const listener = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openPalette();
      }
    };
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);
  useEffect(() => {
    document.title = current + " · Skill Reliability Studio";
    setMobile(false);
    setPalette(false);
    window.scrollTo(0, 0);
  }, [current]);
  return (
    <div
      className={
        "shell " +
        (collapsed ? "collapsed " : "") +
        (mobile ? "mobile-open" : "")
      }
    >
      <a className="skip" href="#content">
        Skip to content
      </a>
      {mobile && (
        <button
          className="nav-cover"
          onClick={() => setMobile(false)}
          aria-label="Dismiss navigation"
        />
      )}
      <aside className="sidebar">
        <div className="side-brand">
          <Brand />
          <button
            className="mobile-close icon-btn"
            aria-label="Close navigation"
            onClick={() => setMobile(false)}
          >
            <X size={19} />
          </button>
        </div>
        <div className="workspace">
          <span className="workspace-symbol">
            <CircleDot size={16} />
          </span>
          <div>
            <b>Evaluation workspace</b>
            <small>
              {(summary.data?.public ?? hostedApi)
                ? "Public demo"
                : "Local workspace"}
            </small>
          </div>
        </div>
        <nav aria-label="Studio navigation">
          {navigation.map(({ name, path, icon: Icon }, i) => (
            <div key={path}>
              {(i === 0 || i === 5) && (
                <span className="nav-label">
                  {i === 0 ? "EVALUATION" : "OPERATIONS"}
                </span>
              )}
              <NavLink to={path} end={i === 0} title={name} aria-label={name}>
                <Icon size={18} />
                <span>{name}</span>
              </NavLink>
            </div>
          ))}
        </nav>
        <div className="sidebar-end">
          <Link to="/">
            <ArrowLeft size={17} />
            <span>Product home</span>
          </Link>
          <button
            className="icon-btn collapse-btn"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => {
              localStorage.setItem(
                "studio-sidebar",
                collapsed ? "open" : "closed",
              );
              setCollapsed(!collapsed);
            }}
          >
            {collapsed ? (
              <PanelLeftOpen size={17} />
            ) : (
              <PanelLeftClose size={17} />
            )}
          </button>
        </div>
      </aside>
      <div className="main-area">
        <header className="topbar">
          <button
            className="icon-btn mobile-menu"
            onClick={() => setMobile(true)}
            aria-label="Open navigation"
          >
            <Menu size={21} />
          </button>
          <div className="breadcrumb">
            <span>Workspace</span>
            <ChevronRight size={14} />
            <strong>{current}</strong>
          </div>
          <div className="top-actions">
            <div className="search-wrap">
              <button
                className="search-button"
                onClick={openPalette}
                aria-label="Search pages"
                aria-keyshortcuts="Control+k Meta+k"
              >
                <Search size={16} />
                <span>Search pages</span>
              </button>
              <kbd aria-hidden="true">Ctrl K</kbd>
            </div>
            <Theme />
          </div>
        </header>
        <main id="content" className="content" tabIndex={-1}>
          <Suspense fallback={<State loading />}>
            <Outlet />
          </Suspense>
        </main>
      </div>
      {palette && (
        <Dialog title="Go to page" close={() => setPalette(false)}>
          <form
            className="palette"
            onSubmit={(event) => {
              event.preventDefault();
              if (matches[0]) {
                navigate(matches[0].path);
                setPalette(false);
              }
            }}
          >
            <input
              autoFocus
              placeholder="Search Studio pages…"
              aria-label="Filter pages"
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
            />
            {matches.length ? (
              matches.map(({ name, path, icon: Icon }) => (
                <Link key={path} to={path} onClick={() => setPalette(false)}>
                  <Icon size={17} />
                  {name}
                  <ChevronRight size={15} />
                </Link>
              ))
            ) : (
              <State empty="No matching pages." />
            )}
          </form>
        </Dialog>
      )}
    </div>
  );
}
const query = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60000,
      retry: (count, error) =>
        count < 1 && (!(error instanceof ApiError) || error.status >= 500),
      refetchOnWindowFocus: false,
    },
  },
});
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={query}>
    <BrowserRouter>
      <Routes>
        <Route index element={<Landing theme={<Theme />} />} />
        <Route path="studio" element={<Shell />}>
          <Route index element={<Overview />} />
          <Route path="extract" element={<Playground />} />
          <Route path="datasets" element={<Explorer />} />
          <Route path="errors" element={<Errors />} />
          <Route path="experiments" element={<Experiments />} />
          <Route path="review" element={<Review />} />
          <Route path="performance" element={<Performance />} />
          <Route path="docs" element={<Docs />} />
        </Route>
        <Route
          path="*"
          element={
            <main className="not-found">
              <State empty="This page could not be found." />
              <Link className="btn primary" to="/">
                Return home
              </Link>
            </main>
          }
        />
      </Routes>
    </BrowserRouter>
  </QueryClientProvider>,
);
