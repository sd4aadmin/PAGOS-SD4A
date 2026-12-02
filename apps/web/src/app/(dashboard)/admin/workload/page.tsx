import { auth } from "@/auth";
import { redirect } from "next/navigation";
import { WorkloadBoard } from "@/components/progress/WorkloadBoard";

export const metadata = { title: "Carga del equipo — SD4A Portal" };

export default async function WorkloadPage() {
  const session = await auth();
  if (!session) redirect("/login");
  if (session.user.role !== "ADMIN") redirect("/dashboard");

  return <WorkloadBoard />;
}
