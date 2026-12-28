import type { Metadata } from "next";
import { RestockView } from "@/components/RestockView";

export const metadata: Metadata = {
  title: "Restock Advice",
};

export default function RestockPage() {
  return <RestockView />;
}
