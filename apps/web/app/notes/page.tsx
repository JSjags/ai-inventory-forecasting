import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Record Note",
};

export default function NotesPage() {
  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <h1>Record a Note</h1>
          <p className="page-subtitle">
            Type a sale, purchase, or expense in English or Pidgin. Works
            offline and syncs automatically when signal returns.
          </p>
        </div>
        <span className="badge badge--info">
          <span aria-hidden="true">i</span>
          <span>Offline-ready shell</span>
        </span>
      </div>

      <section className="card form-stack" aria-labelledby="note-entry-heading">
        <h2 id="note-entry-heading">New Note</h2>

        <div className="field">
          <span className="field-label">Note type</span>
          <div className="segment-group" role="group" aria-label="Note type">
            <button
              type="button"
              className="segment-btn"
              aria-pressed="true"
              disabled
            >
              Sale
            </button>
            <button
              type="button"
              className="segment-btn"
              aria-pressed="false"
              disabled
            >
              Purchase
            </button>
            <button
              type="button"
              className="segment-btn"
              aria-pressed="false"
              disabled
            >
              Expense
            </button>
          </div>
        </div>

        <div className="field">
          <label htmlFor="note-text" className="field-label">
            Write in your own words
          </label>
          <textarea
            id="note-text"
            className="textarea"
            placeholder='Example: "I don sell 4 pack Peak milk, 2,500 each"'
            readOnly
          />
          <span className="field-hint">
            Full draft extraction, confirmation screen, manual fallback (503),
            and IndexedDB offline outbox arrive in E11-S3 and E11-S4.
          </span>
        </div>

        <button type="button" className="btn btn--primary" disabled>
          Extract draft (coming in E11-S3)
        </button>
      </section>
    </div>
  );
}
