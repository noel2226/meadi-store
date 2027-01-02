import { useEffect, useState } from "react";
import { exportNewsletterSubscribers, getNewsletterSubscriber, listNewsletterSubscribers } from "../../services/newsletterAdminService.js";
import "./NewsletterSubscribers.css";

export default function NewsletterSubscribers() {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [selected, setSelected] = useState(null);
  const [state, setState] = useState("loading");
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState(false);

  useEffect(() => {
    let active = true;
    setState("loading");
    listNewsletterSubscribers({ search, status, page }).then((value) => {
      if (active) { setData(value); setState("ready"); setError(""); }
    }).catch((failure) => { if (active) { setState("error"); setError(failure.message); } });
    return () => { active = false; };
  }, [search, status, page]);

  async function showDetails(id) {
    try { setSelected(await getNewsletterSubscriber(id)); }
    catch (failure) { setError(failure.message); setState("error"); }
  }

  async function downloadCsv() {
    setExporting(true);
    try {
      const blob = await exportNewsletterSubscribers();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url; link.download = "newsletter-subscribers.csv"; link.click();
      URL.revokeObjectURL(url);
    } catch (failure) { setError(failure.message); }
    finally { setExporting(false); }
  }

  return <section className="newsletter-admin">
    <div className="newsletter-admin-stats">
      {[["All", "total"], ["Subscribed", "subscribed"], ["Pending", "pending"], ["Unsubscribed", "unsubscribed"]].map(([label, key]) =>
        <article className="admin-card" key={key}><span>{label}</span><strong>{data?.stats?.[key] ?? "—"}</strong></article>)}
    </div>
    <div className="newsletter-admin-toolbar">
      <label>Search email<input type="search" value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }} /></label>
      <label>Status<select value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}>
        <option value="">All statuses</option><option value="pending">Pending</option><option value="subscribed">Subscribed</option><option value="unsubscribed">Unsubscribed</option>
      </select></label>
      <button type="button" onClick={downloadCsv} disabled={exporting}>{exporting ? "Exporting…" : "Export subscribed CSV"}</button>
    </div>
    {state === "loading" && <p role="status">Loading subscribers…</p>}
    {state === "error" && <p role="alert">{error || "Subscribers could not be loaded."}</p>}
    {state === "ready" && data?.items?.length === 0 && <p>No subscribers match these filters.</p>}
    {state === "ready" && data?.items?.length > 0 && <div className="newsletter-admin-table-wrap"><table className="admin-table">
      <thead><tr><th>Email</th><th>Status</th><th>Consent</th><th>Subscribed</th><th>Unsubscribed</th><th>Created</th><th /></tr></thead>
      <tbody>{data.items.map((item) => <tr key={item.id}><td>{item.email}</td><td>{item.status}</td>
        <td>{new Date(item.consent_at).toLocaleString()}</td><td>{item.confirmed_at ? new Date(item.confirmed_at).toLocaleString() : "—"}</td>
        <td>{item.unsubscribed_at ? new Date(item.unsubscribed_at).toLocaleString() : "—"}</td><td>{new Date(item.created_at).toLocaleString()}</td>
        <td><button type="button" onClick={() => showDetails(item.id)}>Details</button></td></tr>)}</tbody>
    </table></div>}
    {data && <div className="newsletter-admin-pagination"><span>{data.total} subscribers</span>
      <button type="button" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>Previous</button>
      <span>Page {data.page} of {Math.max(1, Math.ceil(data.total / data.per_page))}</span>
      <button type="button" disabled={page * data.per_page >= data.total} onClick={() => setPage((value) => value + 1)}>Next</button></div>}
    {selected && <div className="newsletter-admin-modal" role="dialog" aria-modal="true" aria-label="Subscriber details">
      <div className="admin-card"><button type="button" onClick={() => setSelected(null)}>Close</button><h2>{selected.email}</h2>
        <p>Status: {selected.status}</p><p>Consent recorded: {new Date(selected.consent_at).toLocaleString()}</p>
        <h3>Subscription history</h3><ul>{selected.history.map((item, index) => <li key={`${item.event_type}-${index}`}>{item.event_type} — {new Date(item.created_at).toLocaleString()}</li>)}</ul>
      </div></div>}
  </section>;
}
