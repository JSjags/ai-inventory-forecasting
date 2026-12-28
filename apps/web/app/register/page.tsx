import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Create account",
};

export default function RegisterPage() {
  return (
    <section className="card auth-card" aria-labelledby="register-heading">
      <div className="page-stack">
        <div>
          <h1 id="register-heading">Create your shop</h1>
          <p className="page-subtitle">
            Set up your trader account to track stock and restock advice.
          </p>
        </div>

        <form className="form-stack" action="#">
          <div className="field">
            <label htmlFor="reg-name" className="field-label">
              Your name
            </label>
            <input
              id="reg-name"
              name="name"
              type="text"
              autoComplete="name"
              placeholder="e.g. Chidi Okafor"
              className="input"
            />
          </div>

          <div className="field">
            <label htmlFor="reg-shop" className="field-label">
              Shop name
            </label>
            <input
              id="reg-shop"
              name="shop_name"
              type="text"
              placeholder="e.g. Chidi Provision Store"
              className="input"
            />
          </div>

          <div className="field">
            <label htmlFor="reg-phone" className="field-label">
              Phone number (or email)
            </label>
            <input
              id="reg-phone"
              name="phone"
              type="tel"
              autoComplete="tel"
              placeholder="0803 000 0000"
              className="input"
            />
          </div>

          <div className="field">
            <label htmlFor="reg-lang" className="field-label">
              Note language
            </label>
            <select
              id="reg-lang"
              name="preferred_language"
              defaultValue="en"
              className="select"
            >
              <option value="en">English</option>
              <option value="pcm">Nigerian Pidgin</option>
            </select>
          </div>

          <div className="field">
            <label htmlFor="reg-password" className="field-label">
              Password
            </label>
            <input
              id="reg-password"
              name="password"
              type="password"
              autoComplete="new-password"
              placeholder="At least 8 characters"
              className="input"
            />
          </div>

          <button type="button" className="btn btn--primary btn--full" disabled>
            Create account (wiring in E11-S2)
          </button>
        </form>

        <hr className="divider" />

        <div className="btn-row" style={{ justifyContent: "space-between" }}>
          <Link href="/login" className="btn btn--secondary">
            Already have an account?
          </Link>
          <Link href="/" className="btn btn--secondary">
            Back to Home
          </Link>
        </div>
      </div>
    </section>
  );
}
