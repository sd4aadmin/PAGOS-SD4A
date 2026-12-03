import { auth } from "@/auth";
import { redirect } from "next/navigation";
import { ReceivablesBoard } from "@/components/payments/ReceivablesBoard";

export const metadata = { title: "Cartera — SD4A Portal" };

export default async function ReceivablesPage() {
  const session = await auth();
  if (!session) redirect("/login");
  if (session.user.role !== "ADMIN") redirect("/dashboard");

  return <ReceivablesBoard />;
}
