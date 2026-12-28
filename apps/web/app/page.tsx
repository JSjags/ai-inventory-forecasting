import Link from "next/link";
import { formatNaira, formatQuantity } from "@/lib/format";

export default function HomePage() {
  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <h1>Shop Overview</h1>
          <p className="page-subtitle">
            Record sales in English or Pidgin and check what to restock next.
          </p>
        </div>
        <Link href="/notes" className="btn btn--primary">
          + Record note
        </Link>
      </div>

      <section className="kpi-grid" aria-label="Shop summary">
        <article className="card">
          <div className="kpi-label">Products tracked</div>
          <div className="kpi-value tabular-nums">0</div>
          <p className="kpi-note">Connect your shop to sync live stock</p>
        </article>

        <article className="card">
          <div className="kpi-label">Restock alerts</div>
          <div className="kpi-value tabular-nums">0</div>
          <p className="kpi-note">Server advice updates after sales & nightly runs</p>
        </article>

        <article className="card">
          <div className="kpi-label">Waiting to sync</div>
          <div className="kpi-value tabular-nums">0</div>
          <p className="kpi-note">Notes saved offline queue safely here</p>
        </article>
      </section>

      <section className="card" aria-labelledby="restock-preview-heading">
        <div className="card-header">
          <h2 id="restock-preview-heading">Restock Advice</h2>
          <span className="badge badge--info">
            <span aria-hidden="true">i</span>
            <span>Ready for live data</span>
          </span>
        </div>
        <p className="text-muted">
          Once you sign in and record sales, this list shows plain-English buy
          recommendations calculated by the server — for example:
        </p>
        <div style={{ marginTop: 12 }} className="card card--warning">
          <div className="card-header" style={{ marginBottom: 6 }}>
            <span className="badge badge--warning">
              <span aria-hidden="true">!</span>
              <span>Restock due</span>
            </span>
            <span className="tabular-nums" style={{ fontWeight: 600 }}>
              {formatNaira(120000, { maximumFractionDigits: 0 })}
            </span>
          </div>
          <p style={{ fontWeight: 600 }}>
            Buy {formatQuantity(4, "cartons")} of Peak milk (about{" "}
            <span className="tabular-nums">
              {formatNaira(120000, { maximumFractionDigits: 0 })}
            </span>
            )
          </p>
          <p className="field-hint" style={{ marginTop: 4 }}>
            Sample preview format · Live recommendations arrive in E11-S5.
          </p>
        </div>
      </section>

      <section className="card" aria-labelledby="quick-actions-heading">
        <div className="card-header">
          <h2 id="quick-actions-heading">Quick Actions</h2>
        </div>
        <div className="btn-row">
          <Link href="/notes" className="btn btn--primary">
            + Record note
          </Link>
          <Link href="/products" className="btn btn--secondary">
            Manage products
          </Link>
          <Link href="/restock" className="btn btn--secondary">
            View restock list
          </Link>
          <Link href="/login" className="btn btn--secondary">
            Sign in
          </Link>
        </div>
      </section>
    </div>
  );
}
