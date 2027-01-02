import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { getAdminIdentity } from "../../services/dashboardService.js";
import { currentAdminPage, navigation } from "./dashboardView.js";

export default function AdminDashboard() {
  const { logout } = useAuth();
  const location = useLocation();
  const page = currentAdminPage(location.pathname);
  const [navOpen, setNavOpen] = useState(false);
  const [account, setAccount] = useState(null);
  const [logoutStatus, setLogoutStatus] = useState("idle");

  useEffect(() => { setNavOpen(false); }, [location.pathname]);
  useEffect(() => {
    let active = true;
    getAdminIdentity().then((data) => { if (active) setAccount(data); }).catch(() => {
      // A failed identity request does not prevent use of an already checked session.
    });
    return () => { active = false; };
  }, []);

  async function handleLogout() {
    setLogoutStatus("pending");
    try {
      await logout();
      setLogoutStatus("idle");
    } catch {
      setLogoutStatus("error");
    }
  }

  return <div className="admin-dashboard">
    {navOpen && <button type="button" className="admin-nav-backdrop" aria-label="Close navigation" onClick={() => setNavOpen(false)} />}
    <aside id="admin-sidebar" className={`admin-sidebar${navOpen ? " admin-sidebar-open" : ""}`} aria-label="Administration sections">
      <div className="admin-sidebar-brand"><span className="admin-brand-name">Meadi</span><span className="admin-brand-role">Administration</span></div>
      <nav className="admin-nav" aria-label="Primary"><div className="admin-nav-sections">
        {navigation.map((section) => <div className="admin-nav-section" key={section.heading}>
          <h2>{section.heading}</h2><ul className="admin-nav-list">{section.items.map((item) => <li key={item.path}>
            <NavLink to={item.path} end={item.path === "/adminmeadi"} className="admin-nav-item">{item.label}</NavLink>
          </li>)}</ul>
        </div>)}
      </div></nav>
    </aside>
    <div className="admin-workspace">
      <header className="admin-header">
        <div className="admin-header-top"><button type="button" className="admin-menu-toggle" aria-controls="admin-sidebar" aria-expanded={navOpen}
          onClick={() => setNavOpen((open) => !open)}>{navOpen ? "Close menu" : "Menu"}</button>
          <div className="admin-header-brand">Meadi Store Administration</div>
          <div className="admin-header-account"><span>{account?.email || account?.username || "Administrator"}</span><button type="button" onClick={handleLogout} disabled={logoutStatus === "pending"}>
            {logoutStatus === "pending" ? "Logging out…" : "Logout"}</button></div>
        </div>
        <nav className="admin-breadcrumb" aria-label="Breadcrumb"><Link to="/adminmeadi">Overview</Link>
          {page.path !== "/adminmeadi" && <><span aria-hidden="true">/</span>{page.detail ? <Link to={page.path}>{page.label}</Link> : <span aria-current="page">{page.label}</span>}</>}
          {page.detail && <><span aria-hidden="true">/</span><span aria-current="page">Details</span></>}
        </nav>
        <h1 className="admin-header-title">{page.title}</h1>
        {logoutStatus === "error" && <p role="alert" className="admin-header-error">Couldn’t log out. Please try again.</p>}
      </header>
      <main id="admin-content" className="admin-main"><Outlet /></main>
    </div>
  </div>;
}
