import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";

export default function AdminDashboard() {
  const { logout } = useAuth();
  const [logoutStatus, setLogoutStatus] = useState("idle");

  async function handleLogout() {
    setLogoutStatus("pending");
    try {
      await logout();
      setLogoutStatus("idle");
    } catch {
      setLogoutStatus("error");
    }
  }

  return (
    <div className="admin-dashboard">
      <aside className="admin-sidebar" aria-label="Administration sections">
        <div className="admin-sidebar-brand">
          <span className="admin-brand-name">Meadi</span>
          <span className="admin-brand-role">Administration</span>
        </div>
        <nav className="admin-nav" aria-label="Primary">
          <ul className="admin-nav-list">
            <li><NavLink to="/adminmeadi" end className="admin-nav-item">Dashboard</NavLink></li>
            <li><NavLink to="/adminmeadi/books" className="admin-nav-item">Books</NavLink></li>
            <li className="admin-nav-item">Inventory</li>
            <li className="admin-nav-item">Customers</li>
            <li className="admin-nav-item">Orders</li>
            <li className="admin-nav-item">Payments</li>
            <li className="admin-nav-item">Deliveries</li>
          </ul>
        </nav>
      </aside>

      <div className="admin-workspace">
        <header className="admin-header">
          <h1 className="admin-header-title">Meadi Store Administration</h1>
          <p className="admin-header-subtitle">Bookstore management</p>
          <button type="button" onClick={handleLogout} disabled={logoutStatus === "pending"}>
            {logoutStatus === "pending" ? "Logging out…" : "Logout"}
          </button>
          {logoutStatus === "error" && (
            <p role="alert">Couldn’t log out. Please try again.</p>
          )}
        </header>

        <main className="admin-main">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export function DashboardOverview() {
  return (
    <section className="admin-overview" aria-labelledby="overview-heading">
      <h2 id="overview-heading" className="admin-section-title">Overview</h2>
      <p className="admin-overview-note">
        Store activity, catalog status and inventory summaries will
        appear here once the dashboard is connected to the Meadi Store
        API.
      </p>
      <div className="admin-overview-grid">
        <section className="admin-overview-card" aria-label="Catalog">
          <h3 className="admin-card-title">Catalog</h3>
          <p className="admin-card-text">
            Bilingual book listings, publishing status and catalog management.
          </p>
        </section>
        <section className="admin-overview-card" aria-label="Inventory">
          <h3 className="admin-card-title">Inventory</h3>
          <p className="admin-card-text">
            Stock levels and availability for the storefront.
          </p>
        </section>
        <section className="admin-overview-card" aria-label="Storefront">
          <h3 className="admin-card-title">Storefront</h3>
          <p className="admin-card-text">
            Public catalog health and customer-facing activity.
          </p>
        </section>
      </div>
    </section>
  );
}
