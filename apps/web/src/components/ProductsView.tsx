"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useMemo, useState } from "react";
import { apiClient, type Product } from "@/lib/api/client";
import { formatApiError } from "@/lib/api/errors";
import { formatNaira, formatQuantity } from "@/lib/format";
import { costPerBaseUnitToPurchaseUnit } from "@/lib/products/unitCost";
import { AlertBanner } from "./AlertBanner";
import { useAuth } from "./AuthProvider";
import { ProductFormModal } from "./ProductFormModal";
import { ProductsSkeleton } from "./Skeletons";
import { StockAdjustmentModal } from "./StockAdjustmentModal";

export const PRODUCTS_QUERY_KEY = ["products"] as const;

function matchesSearch(product: Product, query: string): boolean {
  const needle = query.trim().toLowerCase();
  if (needle.length === 0) {
    return true;
  }

  if ((product.name ?? "").toLowerCase().includes(needle)) {
    return true;
  }
  if ((product.unit ?? "").toLowerCase().includes(needle)) {
    return true;
  }
  if ((product.purchase_unit ?? "").toLowerCase().includes(needle)) {
    return true;
  }
  return (product.aliases ?? []).some((alias) =>
    alias.toLowerCase().includes(needle),
  );
}

function getPurchaseSummary(product: Product): {
  label: string;
  factor: number | null;
} | null {
  const baseUnit = product.unit ?? "unit";
  const purchaseUnit = product.purchase_unit ?? null;
  const conversions = product.unit_conversions ?? {};

  if (purchaseUnit && purchaseUnit in conversions) {
    const factor = conversions[purchaseUnit];
    if (factor !== undefined && factor > 0) {
      return {
        label: `1 ${purchaseUnit} = ${formatQuantity(factor, baseUnit)}`,
        factor,
      };
    }
  }

  const firstEntry = Object.entries(conversions)[0];
  if (firstEntry) {
    const [unitName, factor] = firstEntry;
    return {
      label: `1 ${unitName} = ${formatQuantity(factor, baseUnit)}`,
      factor,
    };
  }

  if (purchaseUnit) {
    return {
      label: `Bought by ${purchaseUnit}`,
      factor: null,
    };
  }

  return null;
}

export function ProductsView() {
  const { status, isAuthenticated } = useAuth();
  const [search, setSearch] = useState("");
  const [modalMode, setModalMode] = useState<"create" | "edit" | null>(null);
  const [editingProduct, setEditingProduct] = useState<Product | null>(null);
  const [adjustingProduct, setAdjustingProduct] = useState<Product | null>(
    null,
  );
  const [feedback, setFeedback] = useState<string | null>(null);

  const productsQuery = useQuery({
    queryKey: PRODUCTS_QUERY_KEY,
    queryFn: ({ signal }) => apiClient.listProducts(signal),
    enabled: isAuthenticated,
  });

  const products = useMemo(
    () => productsQuery.data ?? [],
    [productsQuery.data],
  );

  const filteredProducts = useMemo(
    () => products.filter((product) => matchesSearch(product, search)),
    [products, search],
  );

  const outOfStockCount = useMemo(
    () => products.filter((product) => (product.stock_on_hand ?? 0) <= 0).length,
    [products],
  );

  function openCreateModal() {
    setFeedback(null);
    setEditingProduct(null);
    setModalMode("create");
  }

  function openEditModal(product: Product) {
    setFeedback(null);
    setEditingProduct(product);
    setModalMode("edit");
  }

  function openAdjustModal(product: Product) {
    setFeedback(null);
    setAdjustingProduct(product);
  }

  if (status === "loading") {
    return (
      <div className="page-stack">
        <div className="page-header">
          <div>
            <h1>Products &amp; Stock</h1>
            <p className="page-subtitle">
              Track base units, carton conversions, prices in Naira, and
              supplier lead times.
            </p>
          </div>
        </div>
        <ProductsSkeleton />
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="page-stack">
        <div className="page-header">
          <div>
            <h1>Products &amp; Stock</h1>
            <p className="page-subtitle">
              Track base units, carton conversions, prices in Naira, and
              supplier lead times.
            </p>
          </div>
        </div>

        <section
          className="card page-stack"
          aria-labelledby="products-auth-heading"
        >
          <div className="card-header" style={{ marginBottom: 0 }}>
            <h2 id="products-auth-heading">Sign in to manage products</h2>
            <span className="badge badge--warning">
              <span aria-hidden="true">!</span>
              <span>Signed out</span>
            </span>
          </div>
          <p className="text-muted">
            Sign in or create a shop account to view live stock on hand, add
            products, and record physical stock counts.
          </p>
          <div className="btn-row">
            <Link href="/login" className="btn btn--primary">
              Sign in
            </Link>
            <Link href="/register" className="btn btn--secondary">
              Create account
            </Link>
          </div>
        </section>
      </div>
    );
  }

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
        <button
          type="button"
          className="btn btn--primary"
          onClick={openCreateModal}
        >
          + Add product
        </button>
      </div>

      {feedback ? (
        <AlertBanner variant="success">{feedback}</AlertBanner>
      ) : null}

      {productsQuery.isError ? (
        <div className="page-stack">
          <AlertBanner variant="danger">
            {formatApiError(productsQuery.error)}
          </AlertBanner>
          <div className="btn-row">
            <button
              type="button"
              className="btn btn--secondary"
              onClick={() => void productsQuery.refetch()}
            >
              Try again
            </button>
          </div>
        </div>
      ) : null}

      {productsQuery.isLoading ? (
        <ProductsSkeleton />
      ) : (
        <>
          <section className="kpi-grid" aria-label="Product summary">
            <article className="card">
              <div className="kpi-label">Active products</div>
              <div className="kpi-value tabular-nums">{products.length}</div>
              <p className="kpi-note">Tracked in your shop catalogue</p>
            </article>

            <article className="card">
              <div className="kpi-label">In stock</div>
              <div className="kpi-value tabular-nums">
                {products.length - outOfStockCount}
              </div>
              <p className="kpi-note">Products with stock above zero</p>
            </article>

            <article className="card">
              <div className="kpi-label">Out of stock</div>
              <div className="kpi-value tabular-nums">{outOfStockCount}</div>
              <p className="kpi-note">Zero base units remaining</p>
            </article>
          </section>

          <div className="search-bar">
            <div className="search-input-wrap">
              <label htmlFor="product-search" className="sr-only">
                Search products
              </label>
              <input
                id="product-search"
                type="search"
                className="input"
                placeholder="Search by product name, alias, or unit..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            {search.trim().length > 0 ? (
              <button
                type="button"
                className="btn btn--secondary"
                onClick={() => setSearch("")}
              >
                Clear
              </button>
            ) : null}
          </div>

          {products.length === 0 ? (
        <section
          className="card page-stack"
          aria-labelledby="products-empty-heading"
        >
          <h2 id="products-empty-heading">No products yet</h2>
          <p className="text-muted">
            Add your first product with its base unit, carton conversion, and
            prices in Naira so you can record sales and track stock.
          </p>
          <div className="btn-row">
            <button
              type="button"
              className="btn btn--primary"
              onClick={openCreateModal}
            >
              + Add your first product
            </button>
          </div>
        </section>
      ) : filteredProducts.length === 0 ? (
        <section className="card page-stack">
          <h2>No matching products</h2>
          <p className="text-muted">
            No products matched &ldquo;{search.trim()}&rdquo;.
          </p>
          <div className="btn-row">
            <button
              type="button"
              className="btn btn--secondary"
              onClick={() => setSearch("")}
            >
              Show all products
            </button>
          </div>
        </section>
      ) : (
        <div className="product-grid" aria-label="Product list">
          {filteredProducts.map((product) => {
            const stock = product.stock_on_hand ?? 0;
            const baseUnit = product.unit ?? "unit";
            const costPrice = product.cost_price ?? 0;
            const sellingPrice = product.selling_price ?? 0;
            const leadTimeDays = product.lead_time_days ?? 2;
            const purchaseSummary = getPurchaseSummary(product);
            const purchaseUnitCost =
              product.purchase_unit &&
              purchaseSummary?.factor &&
              product.purchase_unit in (product.unit_conversions ?? {})
                ? costPerBaseUnitToPurchaseUnit(
                    costPrice,
                    purchaseSummary.factor,
                  )
                : null;
            const aliases = product.aliases ?? [];

            return (
              <article
                key={String(product.product_id ?? product.name)}
                className="card product-card"
              >
                <div className="product-card-top">
                  <div>
                    <h3 className="product-title">
                      {product.name ?? "Unnamed product"}
                    </h3>
                    {aliases.length > 0 ? (
                      <div
                        className="chip-list"
                        style={{ marginTop: 6 }}
                        aria-label="Aliases"
                      >
                        {aliases.map((alias) => (
                          <span key={alias} className="chip">
                            {alias}
                          </span>
                        ))}
                      </div>
                    ) : null}
                  </div>

                  {stock <= 0 ? (
                    <span className="badge badge--danger tabular-nums">
                      <span aria-hidden="true">✕</span>
                      <span>Out of stock · {formatQuantity(stock, baseUnit)}</span>
                    </span>
                  ) : (
                    <span className="badge badge--success tabular-nums">
                      <span aria-hidden="true">✓</span>
                      <span>In stock · {formatQuantity(stock, baseUnit)}</span>
                    </span>
                  )}
                </div>

                <div className="product-metrics">
                  <div className="product-metric">
                    <span className="product-metric-label">
                      Cost / {baseUnit}
                    </span>
                    <span className="product-metric-value tabular-nums">
                      {formatNaira(costPrice)}
                    </span>
                    {purchaseUnitCost !== null && product.purchase_unit ? (
                      <span className="field-hint tabular-nums">
                        {formatNaira(purchaseUnitCost)} / {product.purchase_unit}
                      </span>
                    ) : null}
                  </div>

                  <div className="product-metric">
                    <span className="product-metric-label">
                      Selling / {baseUnit}
                    </span>
                    <span className="product-metric-value tabular-nums">
                      {formatNaira(sellingPrice)}
                    </span>
                  </div>
                </div>

                <div className="product-meta">
                  <span>
                    Lead time:{" "}
                    <strong className="tabular-nums">
                      {leadTimeDays} {leadTimeDays === 1 ? "day" : "days"}
                    </strong>
                  </span>
                  {purchaseSummary ? (
                    <span>
                      Pack: <strong>{purchaseSummary.label}</strong>
                    </span>
                  ) : (
                    <span>
                      Unit: <strong>{baseUnit}</strong>
                    </span>
                  )}
                  {product.expected_weekly_sales !== null &&
                  product.expected_weekly_sales !== undefined ? (
                    <span>
                      Est. weekly:{" "}
                      <strong className="tabular-nums">
                        {formatQuantity(product.expected_weekly_sales, baseUnit)}
                      </strong>
                    </span>
                  ) : null}
                </div>

                <div className="product-actions">
                  <button
                    type="button"
                    className="btn btn--secondary"
                    onClick={() => openAdjustModal(product)}
                  >
                    Stock count
                  </button>
                  <button
                    type="button"
                    className="btn btn--secondary"
                    onClick={() => openEditModal(product)}
                  >
                    Edit
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
        </>
      )}

      {modalMode !== null ? (
        <ProductFormModal
          key={
            modalMode === "edit"
              ? `edit-${String(editingProduct?.product_id ?? "unknown")}`
              : "create"
          }
          product={modalMode === "edit" ? editingProduct : null}
          onClose={() => {
            setModalMode(null);
            setEditingProduct(null);
          }}
          onSaved={(saved, mode) => {
            setModalMode(null);
            setEditingProduct(null);
            setFeedback(
              mode === "create"
                ? `Added "${saved.name ?? "product"}" to your catalogue.`
                : `Updated "${saved.name ?? "product"}".`,
            );
          }}
        />
      ) : null}

      {adjustingProduct !== null ? (
        <StockAdjustmentModal
          key={`adjust-${String(adjustingProduct.product_id ?? "unknown")}`}
          product={adjustingProduct}
          onClose={() => setAdjustingProduct(null)}
          onAdjusted={(updated) => {
            setAdjustingProduct(null);
            setFeedback(
              `Updated stock for "${updated.name ?? "product"}" to ${formatQuantity(updated.stock_on_hand ?? 0, updated.unit)}.`,
            );
          }}
        />
      ) : null}
    </div>
  );
}
