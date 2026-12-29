"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { z } from "zod";
import type { RegisterRequest } from "@/lib/api/client";
import { formatApiError } from "@/lib/api/errors";
import { AlertBanner } from "./AlertBanner";
import { AuthLayoutShell } from "./AuthLayoutShell";
import { useAuth } from "./AuthProvider";
import { CustomSelect } from "./CustomSelect";

const registerSchema = z
  .object({
    name: z.string().trim().min(1, "Enter your name."),
    shop_name: z.string().trim().min(1, "Enter your shop name."),
    phone: z.string().trim(),
    email: z.string().trim(),
    preferred_language: z.enum(["en", "pcm"]),
    password: z
      .string()
      .min(8, "Password must be at least 8 characters long."),
  })
  .superRefine((data, ctx) => {
    if (data.phone.length === 0 && data.email.length === 0) {
      ctx.addIssue({
        code: "custom",
        path: ["phone"],
        message: "Enter a phone number or an email address (at least one).",
      });
    }
    if (data.email.length > 0) {
      const emailCheck = z.email().safeParse(data.email);
      if (!emailCheck.success) {
        ctx.addIssue({
          code: "custom",
          path: ["email"],
          message: "Enter a valid email address.",
        });
      }
    }
  });

interface FieldErrors {
  name?: string;
  shop_name?: string;
  phone?: string;
  email?: string;
  password?: string;
}

export function RegisterForm() {
  const router = useRouter();
  const { register } = useAuth();

  const [name, setName] = useState("");
  const [shopName, setShopName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [preferredLanguage, setPreferredLanguage] = useState<"en" | "pcm">(
    "en",
  );
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  function clearFieldError(field: keyof FieldErrors) {
    if (fieldErrors[field]) {
      setFieldErrors((prev) => ({ ...prev, [field]: undefined }));
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setApiError(null);

    const parsed = registerSchema.safeParse({
      name,
      shop_name: shopName,
      phone,
      email,
      preferred_language: preferredLanguage,
      password,
    });

    if (!parsed.success) {
      const nextErrors: FieldErrors = {};
      for (const issue of parsed.error.issues) {
        const key = issue.path[0];
        if (
          (key === "name" ||
            key === "shop_name" ||
            key === "phone" ||
            key === "email" ||
            key === "password") &&
          !nextErrors[key]
        ) {
          nextErrors[key] = issue.message;
        }
      }
      setFieldErrors(nextErrors);
      return;
    }

    setFieldErrors({});
    setSubmitting(true);

    const payload: RegisterRequest = {
      name: parsed.data.name,
      shop_name: parsed.data.shop_name,
      password: parsed.data.password,
      preferred_language: parsed.data.preferred_language,
      ...(parsed.data.phone.length > 0 ? { phone: parsed.data.phone } : {}),
      ...(parsed.data.email.length > 0 ? { email: parsed.data.email } : {}),
    };

    try {
      await register(payload);
      router.replace("/products");
    } catch (err) {
      setApiError(formatApiError(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AuthLayoutShell mode="register">
      <section className="card auth-card" aria-labelledby="register-heading">
        <div className="page-stack">
          <div>
            <span className="badge badge--compact badge--accent">
              FREE SHOP ACCOUNT
            </span>
            <h1 id="register-heading" style={{ marginTop: 10 }}>
              Create your shop
            </h1>
            <p className="page-subtitle">
              Set up your trader account to track stock and restock advice.
            </p>
          </div>

        {apiError ? <AlertBanner variant="danger">{apiError}</AlertBanner> : null}

        <form className="form-stack" onSubmit={handleSubmit} noValidate>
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
              className={fieldErrors.name ? "input input--error" : "input"}
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                clearFieldError("name");
              }}
              aria-invalid={Boolean(fieldErrors.name)}
              aria-describedby={fieldErrors.name ? "reg-name-error" : undefined}
              disabled={submitting}
              required
            />
            {fieldErrors.name ? (
              <p id="reg-name-error" className="field-error">
                {fieldErrors.name}
              </p>
            ) : null}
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
              className={
                fieldErrors.shop_name ? "input input--error" : "input"
              }
              value={shopName}
              onChange={(e) => {
                setShopName(e.target.value);
                clearFieldError("shop_name");
              }}
              aria-invalid={Boolean(fieldErrors.shop_name)}
              aria-describedby={
                fieldErrors.shop_name ? "reg-shop-error" : undefined
              }
              disabled={submitting}
              required
            />
            {fieldErrors.shop_name ? (
              <p id="reg-shop-error" className="field-error">
                {fieldErrors.shop_name}
              </p>
            ) : null}
          </div>

          <div className="field">
            <label htmlFor="reg-phone" className="field-label">
              Phone number
            </label>
            <input
              id="reg-phone"
              name="phone"
              type="tel"
              autoComplete="tel"
              placeholder="0803 000 0000"
              className={fieldErrors.phone ? "input input--error" : "input"}
              value={phone}
              onChange={(e) => {
                setPhone(e.target.value);
                clearFieldError("phone");
              }}
              aria-invalid={Boolean(fieldErrors.phone)}
              aria-describedby={
                fieldErrors.phone ? "reg-phone-error" : "reg-contact-hint"
              }
              disabled={submitting}
            />
            {fieldErrors.phone ? (
              <p id="reg-phone-error" className="field-error">
                {fieldErrors.phone}
              </p>
            ) : null}
          </div>

          <div className="field">
            <label htmlFor="reg-email" className="field-label">
              Email address
            </label>
            <input
              id="reg-email"
              name="email"
              type="email"
              autoComplete="email"
              placeholder="trader@example.com"
              className={fieldErrors.email ? "input input--error" : "input"}
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                clearFieldError("email");
                clearFieldError("phone");
              }}
              aria-invalid={Boolean(fieldErrors.email)}
              aria-describedby={
                fieldErrors.email ? "reg-email-error" : "reg-contact-hint"
              }
              disabled={submitting}
            />
            {fieldErrors.email ? (
              <p id="reg-email-error" className="field-error">
                {fieldErrors.email}
              </p>
            ) : (
              <p id="reg-contact-hint" className="field-hint">
                Provide a phone number, an email address, or both.
              </p>
            )}
          </div>

          <div className="field">
            <label htmlFor="reg-lang" className="field-label">
              Note language
            </label>
            <CustomSelect
              id="reg-lang"
              name="preferred_language"
              value={preferredLanguage}
              onChange={(val) =>
                setPreferredLanguage(val === "pcm" ? "pcm" : "en")
              }
              disabled={submitting}
              options={[
                {
                  value: "en",
                  label: "English",
                  hint: "Standard English shop notes",
                  badge: "EN",
                },
                {
                  value: "pcm",
                  label: "Nigerian Pidgin",
                  hint: "Pidgin & mixed English notes",
                  badge: "PCM",
                },
              ]}
            />
          </div>

          <div className="field">
            <label htmlFor="reg-password" className="field-label">
              Password
            </label>
            <div className="input-group">
              <input
                id="reg-password"
                name="password"
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                placeholder="At least 8 characters"
                className={
                  fieldErrors.password ? "input input--error" : "input"
                }
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value);
                  clearFieldError("password");
                }}
                aria-invalid={Boolean(fieldErrors.password)}
                aria-describedby={
                  fieldErrors.password ? "reg-password-error" : undefined
                }
                disabled={submitting}
                required
              />
              <button
                type="button"
                className="btn btn--secondary"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-pressed={showPassword}
                aria-label={showPassword ? "Hide password" : "Show password"}
                disabled={submitting}
              >
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
            {fieldErrors.password ? (
              <p id="reg-password-error" className="field-error">
                {fieldErrors.password}
              </p>
            ) : null}
          </div>

          <button
            type="submit"
            className="btn btn--primary btn--full"
            disabled={submitting}
          >
            {submitting ? "Creating account..." : "Create account"}
          </button>
        </form>

        <hr className="divider" />

        <div className="auth-switch-row">
          <span className="text-muted">Already have a shop?</span>
          <Link href="/login" className="btn btn--secondary btn--compact">
            Sign in
          </Link>
        </div>
      </div>
    </section>
    </AuthLayoutShell>
  );
}
