"use client";

import { useEffect, useId } from "react";

interface ConfirmModalProps {
  open: boolean;
  title: string;
  description: string;
  detail?: string | null;
  confirmLabel: string;
  confirmPendingLabel?: string;
  cancelLabel?: string;
  variant?: "danger" | "warning";
  isPending?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmModal({
  open,
  title,
  description,
  detail = null,
  confirmLabel,
  confirmPendingLabel = "Working...",
  cancelLabel = "Cancel",
  variant = "danger",
  isPending = false,
  onConfirm,
  onCancel,
}: ConfirmModalProps) {
  const headingId = useId();
  const descId = useId();

  useEffect(() => {
    if (!open) {
      return;
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !isPending) {
        onCancel();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, isPending, onCancel]);

  if (!open) {
    return null;
  }

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget && !isPending) {
          onCancel();
        }
      }}
    >
      <div
        className="modal-dialog modal-dialog--confirm"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={headingId}
        aria-describedby={descId}
      >
        <div
          className={
            variant === "danger"
              ? "modal-header modal-header--danger"
              : "modal-header modal-header--warning"
          }
        >
          <div className="confirm-modal-title">
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.4"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z" />
              <line x1="12" y1="9" x2="12" y2="13" />
              <line x1="12" y1="17" x2="12.01" y2="17" />
            </svg>
            <h2 id={headingId}>{title}</h2>
          </div>
          <button
            type="button"
            className="btn btn--secondary btn--icon"
            onClick={onCancel}
            aria-label="Close confirmation dialog"
            disabled={isPending}
          >
            ✕
          </button>
        </div>

        <div className="modal-body">
          <p id={descId} className="confirm-modal-desc">
            {description}
          </p>
          {detail ? (
            <div className="confirm-modal-detail">
              <span>{detail}</span>
            </div>
          ) : null}
        </div>

        <div className="modal-footer">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={onCancel}
            disabled={isPending}
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            className="btn btn--danger-solid"
            onClick={onConfirm}
            disabled={isPending}
          >
            {isPending ? confirmPendingLabel : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
