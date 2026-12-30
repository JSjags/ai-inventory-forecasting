"use client";

export function DashboardSkeleton({
  includeMetaBar = true,
}: {
  includeMetaBar?: boolean;
}) {
  return (
    <div
      className="page-stack"
      role="status"
      aria-busy="true"
      aria-label="Loading shop overview"
    >
      {/* Meta strip skeleton */}
      {includeMetaBar ? (
        <div className="dashboard-meta-bar">
          <div className="skel skel-line" style={{ width: 190, height: 14 }} />
          <div className="skel skel-btn" style={{ width: 92, height: 40 }} />
        </div>
      ) : null}

      {/* 4-column KPI strip mirroring DashboardView */}
      <section className="kpi-grid kpi-grid--four" aria-hidden="true">
        {[0, 1, 2, 3].map((i) => (
          <article key={i} className="card skel-card">
            <div className="skel skel-line" style={{ width: "58%", height: 11 }} />
            <div
              className="skel skel-line"
              style={{ width: "42%", height: 30, marginTop: 12 }}
            />
            <div
              className="skel skel-line"
              style={{ width: "74%", height: 12, marginTop: 12 }}
            />
          </article>
        ))}
      </section>

      {/* 2x2 Shop Intelligence & Trends analytics deck skeleton */}
      <section className="analytics-grid" aria-hidden="true">
        {[0, 1, 2, 3].map((i) => (
          <article key={i} className="card analytics-card skel-card">
            <div className="analytics-card-head">
              <div style={{ flex: 1 }}>
                <div className="skel skel-line" style={{ width: 96, height: 10 }} />
                <div
                  className="skel skel-line"
                  style={{ width: 168, height: 18, marginTop: 8 }}
                />
              </div>
              <div className="skel skel-pill" style={{ width: 84, height: 28 }} />
            </div>
            <div
              className="skel"
              style={{ width: "100%", height: 150, marginTop: 10 }}
            />
          </article>
        ))}
      </section>

      {/* Urgent Restock Advice card skeleton */}
      <section className="card form-stack" aria-hidden="true">
        <div className="card-header" style={{ marginBottom: 0 }}>
          <div className="status-pill-group">
            <div className="skel skel-line" style={{ width: 200, height: 20 }} />
            <div className="skel skel-pill" style={{ width: 88, height: 24 }} />
          </div>
          <div className="skel skel-btn" style={{ width: 138, height: 40 }} />
        </div>

        <div className="rec-list">
          {[0, 1].map((idx) => (
            <article key={idx} className="card rec-card rec-card--pending">
              <div className="rec-card-top">
                <div className="skel skel-pill" style={{ width: 112, height: 24 }} />
                <div className="skel skel-pill" style={{ width: 92, height: 32 }} />
              </div>
              <div className="skel skel-line" style={{ width: "72%", height: 20 }} />
              <div className="rec-compact-meta">
                <div className="skel skel-line" style={{ width: 150, height: 13 }} />
                <div className="skel skel-line" style={{ width: 160, height: 13 }} />
              </div>
              <div className="rec-actions-bar">
                <div className="btn-row">
                  <div className="skel skel-btn" style={{ width: 130, height: 44 }} />
                  <div className="skel skel-btn" style={{ width: 92, height: 44 }} />
                </div>
              </div>
            </article>
          ))}
        </div>
      </section>

      {/* 7-Day Forecast 2-column grid skeleton */}
      <section className="card form-stack" aria-hidden="true">
        <div className="card-header" style={{ marginBottom: 0 }}>
          <div className="skel skel-line" style={{ width: 210, height: 20 }} />
          <div className="skel skel-btn" style={{ width: 120, height: 40 }} />
        </div>
        <div className="forecast-grid">
          {[0, 1].map((idx) => (
            <div key={idx} className="forecast-card">
              <div className="forecast-card-top">
                <div style={{ flex: 1 }}>
                  <div className="skel skel-line" style={{ width: "62%", height: 17 }} />
                  <div
                    className="skel skel-line"
                    style={{ width: "44%", height: 12, marginTop: 8 }}
                  />
                </div>
                <div className="skel skel-pill" style={{ width: 84, height: 24 }} />
              </div>
              <div className="forecast-sparkline-wrap">
                <div className="skel-bars">
                  {[42, 68, 54, 86, 60, 74, 48].map((h, bIdx) => (
                    <span
                      key={bIdx}
                      className="skel skel-bar"
                      style={{ height: `${String(h)}%` }}
                    />
                  ))}
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

export function ProductsSkeleton() {
  return (
    <div
      className="page-stack"
      role="status"
      aria-busy="true"
      aria-label="Loading products"
    >
      {/* 3-column KPI strip */}
      <section className="kpi-grid" aria-hidden="true">
        {[0, 1, 2].map((i) => (
          <article key={i} className="card skel-card">
            <div className="skel skel-line" style={{ width: "54%", height: 11 }} />
            <div
              className="skel skel-line"
              style={{ width: "36%", height: 30, marginTop: 12 }}
            />
            <div
              className="skel skel-line"
              style={{ width: "70%", height: 12, marginTop: 12 }}
            />
          </article>
        ))}
      </section>

      {/* Search bar skeleton */}
      <div className="skel skel-input" style={{ height: 46 }} aria-hidden="true" />

      {/* 2-column product cards mirroring ProductsView */}
      <div className="product-grid" aria-hidden="true">
        {[0, 1, 2, 3].map((i) => (
          <article key={i} className="card product-card">
            <div className="product-card-top">
              <div className="skel skel-line" style={{ width: "55%", height: 20 }} />
              <div className="skel skel-pill" style={{ width: 118, height: 24 }} />
            </div>
            <div className="chip-list">
              <div className="skel skel-pill" style={{ width: 58, height: 22 }} />
              <div className="skel skel-pill" style={{ width: 74, height: 22 }} />
            </div>
            <div className="product-metrics">
              <div className="product-metric">
                <div className="skel skel-line" style={{ width: "58%", height: 10 }} />
                <div
                  className="skel skel-line"
                  style={{ width: "74%", height: 18, marginTop: 6 }}
                />
                <div
                  className="skel skel-line"
                  style={{ width: "68%", height: 11, marginTop: 6 }}
                />
              </div>
              <div className="product-metric">
                <div className="skel skel-line" style={{ width: "62%", height: 10 }} />
                <div
                  className="skel skel-line"
                  style={{ width: "72%", height: 18, marginTop: 6 }}
                />
              </div>
            </div>
            <div className="product-meta">
              <div className="skel skel-line" style={{ width: 105, height: 13 }} />
              <div className="skel skel-line" style={{ width: 138, height: 13 }} />
            </div>
            <div className="product-actions">
              <div className="skel skel-btn" style={{ width: 116, height: 44 }} />
              <div className="skel skel-btn" style={{ width: 72, height: 44 }} />
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}

export function RestockSkeleton({
  includeMetaBar = true,
}: {
  includeMetaBar?: boolean;
}) {
  return (
    <div
      className="page-stack"
      role="status"
      aria-busy="true"
      aria-label="Loading restock advice"
    >
      {includeMetaBar ? (
        <div className="dashboard-meta-bar" aria-hidden="true">
          <div className="skel skel-line" style={{ width: 180, height: 14 }} />
          <div className="skel skel-btn" style={{ width: 92, height: 40 }} />
        </div>
      ) : null}

      <section className="kpi-grid" aria-hidden="true">
        {[0, 1, 2].map((i) => (
          <article key={i} className="card skel-card">
            <div className="skel skel-line" style={{ width: "56%", height: 11 }} />
            <div
              className="skel skel-line"
              style={{ width: "52%", height: 30, marginTop: 12 }}
            />
            <div
              className="skel skel-line"
              style={{ width: "72%", height: 12, marginTop: 12 }}
            />
          </article>
        ))}
      </section>

      <div className="segment-group segment-group--two" aria-hidden="true">
        <div className="skel skel-btn" style={{ height: 44 }} />
        <div className="skel skel-btn" style={{ height: 44 }} />
      </div>

      <div className="rec-list" aria-hidden="true">
        {[0, 1].map((idx) => (
          <article key={idx} className="card rec-card rec-card--pending">
            <div className="rec-card-top">
              <div className="skel skel-pill" style={{ width: 114, height: 24 }} />
              <div className="skel skel-pill" style={{ width: 98, height: 32 }} />
            </div>
            <div className="skel skel-line" style={{ width: "68%", height: 22 }} />
            <div className="rec-metrics-grid">
              {[0, 1, 2, 3, 4, 5].map((cell) => (
                <div key={cell} className="product-metric">
                  <div
                    className="skel skel-line"
                    style={{ width: "68%", height: 10 }}
                  />
                  <div
                    className="skel skel-line"
                    style={{ width: "55%", height: 18, marginTop: 6 }}
                  />
                </div>
              ))}
            </div>
            <div className="rec-actions-bar">
              <div className="btn-row">
                <div className="skel skel-btn" style={{ width: 132, height: 44 }} />
                <div className="skel skel-btn" style={{ width: 96, height: 44 }} />
              </div>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}

export function NotesQueueSkeleton() {
  return (
    <ul
      className="queue-list"
      role="status"
      aria-busy="true"
      aria-label="Loading notes"
    >
      {[0, 1].map((idx) => (
        <li key={idx} className="queue-item" aria-hidden="true">
          <div className="queue-item-top">
            <div className="confirm-header-title">
              <div className="skel skel-pill" style={{ width: 58, height: 22 }} />
              <div className="skel skel-pill" style={{ width: 112, height: 22 }} />
            </div>
            <div className="skel skel-line" style={{ width: 78, height: 12 }} />
          </div>
          <div className="skel skel-line" style={{ width: "76%", height: 18 }} />
          <div className="queue-item-footer">
            <div className="skel skel-line" style={{ width: 180, height: 13 }} />
            <div className="btn-row">
              <div className="skel skel-btn" style={{ width: 82, height: 42 }} />
              <div className="skel skel-btn" style={{ width: 138, height: 42 }} />
            </div>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function SettingsFormSkeleton() {
  return (
    <div
      className="form-stack"
      role="status"
      aria-busy="true"
      aria-label="Loading restock settings"
    >
      <div className="field-grid" aria-hidden="true">
        <div className="field">
          <div className="skel skel-line" style={{ width: 150, height: 12 }} />
          <div className="skel skel-input" style={{ height: 44 }} />
          <div className="skel skel-line" style={{ width: "80%", height: 11 }} />
        </div>
        <div className="field">
          <div className="skel skel-line" style={{ width: 130, height: 12 }} />
          <div className="skel skel-input" style={{ height: 44 }} />
          <div className="skel skel-line" style={{ width: "75%", height: 11 }} />
        </div>
      </div>
      <div className="skel skel-btn" style={{ width: 170, height: 44 }} aria-hidden="true" />
    </div>
  );
}
