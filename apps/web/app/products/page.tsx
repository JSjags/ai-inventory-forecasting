import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Products",
};

export default function ProductsPage() {
  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <h1>Products &amp; Stock</h1>
          <p className="page-subtitle">
            Track base units, carton conversions, prices in Naira, and supplier
            lead times.
          </p>
        </div>
        <button type="button" className="btn btn--primary" disabled>
          + Add product
        </button>
      </div>

      <section className="card page-stack" aria-labelledby="products-empty-heading">
        <div className="card-header">
          <h2 id="products-empty-heading">Product Catalogue</h2>
          <span className="badge badge--info">
            <span aria-hidden="true">i</span>
            <span>E11-S2 next</span>
          </span>
        </div>
        <p className="text-muted">
          Your shop&apos;s products and live stock on hand will appear here once
          authentication and product forms are wired in E11-S2.
        </p>
        <ul className="info-list">
          <li className="info-row">
            <span>Unit conversions (e.g. 1 carton = 12 packs)</span>
            <span className="badge badge--success">
              <span aria-hidden="true">✓</span>
              <span>Supported</span>
            </span>
          </li>
          <li className="info-row">
            <span>Offline read-only cache (`GET /api/v1/products`)</span>
            <span className="badge badge--success">
              <span aria-hidden="true">✓</span>
              <span>Enabled</span>
            </span>
          </li>
        </ul>
        <div className="btn-row">
          <Link href="/login" className="btn btn--secondary">
            Sign in
          </Link>
        </div>
      </section>
    </div>
  );
}
