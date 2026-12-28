import { describe, expect, it } from "vitest";
import { ApiClientError, type Product } from "../src/lib/api/client";
import {
  buildPurchasePrefillText,
  computeAmount,
  createBlankEditableRow,
  draftEntryToEditableRow,
  getKnownUnitsForProduct,
  isUnitKnownForProduct,
  parseInsufficientStockError,
  parseMlUnavailableError,
  recalculateRowOnFieldChange,
  sumEditableRowsAmount,
  validateAndBuildConfirmEntries,
} from "../src/lib/notes/helpers";

const SAMPLE_PRODUCTS: Product[] = [
  {
    product_id: 10,
    name: "Peak milk",
    unit: "pack",
    purchase_unit: "carton",
    unit_conversions: { carton: 12 },
    cost_price: 2000,
    selling_price: 2500,
    stock_on_hand: 24,
  },
  {
    product_id: 11,
    name: "Indomie",
    unit: "pack",
    purchase_unit: "carton",
    unit_conversions: { carton: 40 },
    cost_price: 300,
    selling_price: 400,
    stock_on_hand: 80,
  },
];

describe("Notes draft calculation & validation helpers (E11-S3, TC2, TC4, TC7, TC9)", () => {
  it("computes amount and auto-syncs when editing quantity or unit_price", () => {
    expect(computeAmount(4, 2500)).toBe(10000);
    expect(computeAmount(1.5, 333.33)).toBe(500);
    expect(computeAmount(0, 2500)).toBeNull();
    expect(computeAmount(4, -100)).toBeNull();

    const row = draftEntryToEditableRow(
      {
        product_id: 10,
        quantity: 4,
        unit: "pack",
        unit_price: 2500,
        needs_check: ["quantity", "amount"],
      },
      "r1",
    );
    expect(row.amount).toBe("10000");

    const updatedQty = recalculateRowOnFieldChange(row, "quantity", "6", "sale");
    expect(updatedQty.amount).toBe("15000");
    expect(updatedQty.needs_check).toEqual([]);

    const updatedPrice = recalculateRowOnFieldChange(
      updatedQty,
      "unit_price",
      "2600",
      "sale",
    );
    expect(updatedPrice.amount).toBe("15600");

    const manualAmount = recalculateRowOnFieldChange(
      updatedPrice,
      "amount",
      "15000",
      "sale",
    );
    expect(manualAmount.amount).toBe("15000");
    expect(manualAmount.amountManuallyEdited).toBe(true);
    expect(sumEditableRowsAmount([manualAmount])).toBe(15000);
  });

  it("validates sale/purchase vs expense confirmability (TC4)", () => {
    // Expense requires positive amount and strips product_id.
    const emptyExpense = createBlankEditableRow("e1", "expense");
    expect(
      validateAndBuildConfirmEntries([emptyExpense], "expense", SAMPLE_PRODUCTS),
    ).toMatchObject({ ok: false });

    const validExpense = {
      ...emptyExpense,
      item_text: "Generator fuel",
      amount: "5000",
    };
    const expenseResult = validateAndBuildConfirmEntries(
      [validExpense],
      "expense",
      SAMPLE_PRODUCTS,
    );
    expect(expenseResult).toEqual({
      ok: true,
      entries: [
        {
          product_id: null,
          item_text: "Generator fuel",
          amount: 5000,
        },
      ],
    });

    // Sale requires product_id, positive quantity, and a known unit conversion.
    const missingProductRow = draftEntryToEditableRow(
      { product_id: null, item_text: "Sugar", quantity: 2, unit: "pack", unit_price: 500 },
      "s1",
    );
    expect(
      validateAndBuildConfirmEntries([missingProductRow], "sale", SAMPLE_PRODUCTS),
    ).toMatchObject({ ok: false });

    const unknownUnitRow = draftEntryToEditableRow(
      { product_id: 10, quantity: 2, unit: "crate", unit_price: 20000 },
      "s2",
    );
    expect(
      validateAndBuildConfirmEntries([unknownUnitRow], "sale", SAMPLE_PRODUCTS),
    ).toMatchObject({ ok: false });

    const validSaleRow = draftEntryToEditableRow(
      { product_id: 10, quantity: 2, unit: "carton", unit_price: 30000 },
      "s3",
    );
    expect(
      validateAndBuildConfirmEntries([validSaleRow], "sale", SAMPLE_PRODUCTS),
    ).toEqual({
      ok: true,
      entries: [
        {
          product_id: 10,
          quantity: 2,
          unit: "carton",
          unit_price: 30000,
          amount: 60000,
        },
      ],
    });
  });

  it("checks known units for a product case-insensitively", () => {
    const peak = SAMPLE_PRODUCTS[0];
    expect(isUnitKnownForProduct("pack", peak)).toBe(true);
    expect(isUnitKnownForProduct("CARTON", peak)).toBe(true);
    expect(isUnitKnownForProduct("bag", peak)).toBe(false);
    expect(getKnownUnitsForProduct(peak)).toEqual(["pack", "carton"]);
  });

  it("parses 422 insufficient_stock details and builds purchase prefill (TC7)", () => {
    const err = new ApiClientError({
      status: 422,
      code: "insufficient_stock",
      message: "Not enough Peak milk in stock (requested 10 pack, only 4 pack available).",
      details: {
        product_id: 10,
        product_name: "Peak milk",
        requested: 10,
        available: 4,
        unit: "pack",
      },
    });

    const parsed = parseInsufficientStockError(err);
    expect(parsed).toEqual({
      product_id: 10,
      product_name: "Peak milk",
      requested: 10,
      available: 4,
      unit: "pack",
      message: "Not enough Peak milk in stock (requested 10 pack, only 4 pack available).",
    });
    expect(buildPurchasePrefillText(parsed!)).toBe("Bought 6 pack Peak milk");

    const otherErr = new ApiClientError({
      status: 422,
      code: "invalid_quantity",
      message: "Quantity must be greater than zero.",
    });
    expect(parseInsufficientStockError(otherErr)).toBeNull();
  });

  it("parses 503 ml_unavailable details with or without note_id (TC9)", () => {
    const withId = new ApiClientError({
      status: 503,
      code: "ml_unavailable",
      message: "Extraction service timed out.",
      details: { note_id: 812 },
    });
    expect(parseMlUnavailableError(withId)).toEqual({
      note_id: 812,
      code: "ml_unavailable",
      message: "Extraction service timed out.",
    });

    const withoutId = new ApiClientError({
      status: 503,
      code: "ml_unavailable",
      message: "Extraction service down.",
      details: null,
    });
    expect(parseMlUnavailableError(withoutId)).toEqual({
      note_id: null,
      code: "ml_unavailable",
      message: "Extraction service down.",
    });

    const not503 = new ApiClientError({
      status: 400,
      code: "bad_request",
      message: "Bad request.",
    });
    expect(parseMlUnavailableError(not503)).toBeNull();
  });
});
