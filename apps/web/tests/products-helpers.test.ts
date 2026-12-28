import { describe, expect, it } from "vitest";
import { ApiClientError } from "../src/lib/api/client";
import { formatApiError, getApiErrorCode } from "../src/lib/api/errors";
import {
  buildUnitConversions,
  costPerBaseUnitToPurchaseUnit,
  costPerPurchaseUnitToBaseUnit,
  parseAliases,
} from "../src/lib/products/unitCost";

describe("costPerPurchaseUnitToBaseUnit", () => {
  it("converts purchase-unit cost to per-base-unit cost accurately", () => {
    expect(costPerPurchaseUnitToBaseUnit(30_000, 12)).toBe(2500);
    expect(costPerPurchaseUnitToBaseUnit(10_000, 3)).toBe(3333.33);
    expect(costPerPurchaseUnitToBaseUnit(0, 12)).toBe(0);
    expect(costPerPurchaseUnitToBaseUnit(4800, 24)).toBe(200);
  });

  it("returns null for zero, negative, or non-finite inputs", () => {
    expect(costPerPurchaseUnitToBaseUnit(30_000, 0)).toBeNull();
    expect(costPerPurchaseUnitToBaseUnit(30_000, -12)).toBeNull();
    expect(costPerPurchaseUnitToBaseUnit(-500, 12)).toBeNull();
    expect(costPerPurchaseUnitToBaseUnit(Number.NaN, 12)).toBeNull();
    expect(costPerPurchaseUnitToBaseUnit(30_000, Number.NaN)).toBeNull();
    expect(costPerPurchaseUnitToBaseUnit(Number.POSITIVE_INFINITY, 12)).toBeNull();
    expect(costPerPurchaseUnitToBaseUnit(30_000, Number.POSITIVE_INFINITY)).toBeNull();
  });

  it("converts back from base-unit cost to purchase-unit cost", () => {
    expect(costPerBaseUnitToPurchaseUnit(2500, 12)).toBe(30_000);
    expect(costPerBaseUnitToPurchaseUnit(0, 12)).toBe(0);
    expect(costPerBaseUnitToPurchaseUnit(-100, 12)).toBeNull();
    expect(costPerBaseUnitToPurchaseUnit(2500, 0)).toBeNull();
  });
});

describe("parseAliases", () => {
  it("trims whitespace, drops blanks, and deduplicates case-insensitively", () => {
    expect(
      parseAliases(" Peak, peak , tin milk, , Evaporated Milk , TIN MILK "),
    ).toEqual(["Peak", "tin milk", "Evaporated Milk"]);
  });

  it("returns an empty array for blank input", () => {
    expect(parseAliases("   , ,  ")).toEqual([]);
  });
});

describe("buildUnitConversions", () => {
  it("normalizes unit keys, ignores blank rows, and accepts valid positive factors", () => {
    const result = buildUnitConversions({
      baseUnit: "Pack",
      purchaseUnit: "Carton",
      rows: [
        { unit: "  Carton ", factor: "12" },
        { unit: "", factor: "" },
        { unit: "Half-Carton", factor: 6 },
      ],
    });

    expect(result).toEqual({
      ok: true,
      conversions: {
        carton: 12,
        "half-carton": 6,
      },
    });
  });

  it("allows omitting purchase unit or setting purchase unit equal to base unit", () => {
    expect(
      buildUnitConversions({
        baseUnit: "pack",
        purchaseUnit: "",
        rows: [],
      }),
    ).toEqual({ ok: true, conversions: {} });

    expect(
      buildUnitConversions({
        baseUnit: "pack",
        purchaseUnit: "Pack",
        rows: [],
      }),
    ).toEqual({ ok: true, conversions: {} });
  });

  it("rejects purchase_unit missing from conversions when different from base unit", () => {
    const result = buildUnitConversions({
      baseUnit: "pack",
      purchaseUnit: "carton",
      rows: [{ unit: "dozen", factor: "12" }],
    });

    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.error).toContain("carton");
    }
  });

  it("rejects zero, negative, non-numeric, duplicate, or incomplete conversion rows", () => {
    expect(
      buildUnitConversions({
        baseUnit: "pack",
        rows: [{ unit: "carton", factor: "0" }],
      }).ok,
    ).toBe(false);

    expect(
      buildUnitConversions({
        baseUnit: "pack",
        rows: [{ unit: "carton", factor: "-4" }],
      }).ok,
    ).toBe(false);

    expect(
      buildUnitConversions({
        baseUnit: "pack",
        rows: [{ unit: "carton", factor: "abc" }],
      }).ok,
    ).toBe(false);

    expect(
      buildUnitConversions({
        baseUnit: "pack",
        rows: [{ unit: "", factor: "12" }],
      }).ok,
    ).toBe(false);

    expect(
      buildUnitConversions({
        baseUnit: "pack",
        rows: [
          { unit: "carton", factor: "12" },
          { unit: "CARTON", factor: "24" },
        ],
      }).ok,
    ).toBe(false);
  });
});

describe("formatApiError", () => {
  it("returns the plain-language message directly from ApiClientError", () => {
    const lockoutErr = new ApiClientError({
      status: 401,
      code: "account_locked",
      message: "Too many failed attempts. Try again in 15 minutes.",
    });
    expect(formatApiError(lockoutErr)).toBe(
      "Too many failed attempts. Try again in 15 minutes.",
    );
    expect(getApiErrorCode(lockoutErr)).toBe("account_locked");

    const duplicateErr = new ApiClientError({
      status: 409,
      code: "duplicate_product",
      message: "A product with that name already exists in your shop.",
    });
    expect(formatApiError(duplicateErr)).toBe(
      "A product with that name already exists in your shop.",
    );
  });

  it("falls back to status-appropriate plain wording when ApiClientError message is blank", () => {
    const blank422 = new ApiClientError({
      status: 422,
      code: "validation_error",
      message: "   ",
    });
    expect(formatApiError(blank422)).toBe(
      "Please check the details you entered and try again.",
    );
  });

  it("formats network failures and unknown errors cleanly", () => {
    expect(formatApiError(new TypeError("Failed to fetch"))).toContain(
      "internet connection",
    );
    expect(formatApiError(new Error("Custom error"))).toBe("Custom error");
    expect(formatApiError(null)).toBe("Something went wrong. Please try again.");
    expect(getApiErrorCode(new Error("non-api"))).toBeNull();
  });
});
