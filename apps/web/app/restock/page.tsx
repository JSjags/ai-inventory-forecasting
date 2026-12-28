import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Restock Advice",
};

export default function RestockPage() {
  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <h1>Restock List</h1>
          <p className="page-subtitle">
            Recommended order quantities and estimated costs calculated on the
            server.
          </p>
        </div>
        <span className="badge badge--info">
          <span aria-hidden="true">i</span>
          <span>Server-calculated</span>
        </span>
      </div>

      <section className="card page-stack" aria-labelledby="restock-states-heading">
        <h2 id="restock-states-heading">Recommendation States</h2>
        <p className="text-muted">
          When live dashboard data is connected in E11-S5, each product alert
          can be marked as Ordered, Received, or Dismissed.
        </p>
        <ul className="info-list">
          <li className="info-row">
            <span>Reorder point reached</span>
            <span className="badge badge--warning">
              <span aria-hidden="true">!</span>
              <span>Restock due</span>
            </span>
          </li>
          <li className="info-row">
            <span>Fewer than 28 days of sales</span>
            <span className="badge badge--info">
              <span aria-hidden="true">i</span>
              <span>Limited history</span>
            </span>
          </li>
          <li className="info-row">
            <span>No sales in 28 days</span>
            <span className="badge badge--danger">
              <span aria-hidden="true">−</span>
              <span>Slow moving</span>
            </span>
          </li>
        </ul>
      </section>
    </div>
  );
}
