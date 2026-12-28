import type { Metadata } from "next";
import { NotesWorkspace } from "@/components/NotesWorkspace";

export const metadata: Metadata = {
  title: "Record Note",
};

export default function NotesPage() {
  return <NotesWorkspace />;
}
