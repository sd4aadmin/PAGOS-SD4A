import { auth } from "@/auth";
import { redirect } from "next/navigation";
import { MyItems } from "@/components/progress/MyItems";

export const metadata = { title: "Mis ítems — SD4A Portal" };

export default async function MyItemsPage() {
  const session = await auth();
  if (!session) redirect("/login");
  if (session.user.role !== "ENGINEER") redirect("/dashboard");

  return <MyItems />;
}
