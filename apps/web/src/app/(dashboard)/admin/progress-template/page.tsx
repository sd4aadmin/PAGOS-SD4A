import { auth } from "@/auth";
import { redirect } from "next/navigation";
import { TemplateEditor } from "@/components/progress/TemplateEditor";

export const metadata = { title: "Plantilla de avance — SD4A Portal" };

export default async function ProgressTemplatePage() {
  const session = await auth();
  if (!session) redirect("/login");
  if (session.user.role !== "ADMIN") redirect("/dashboard");

  return <TemplateEditor />;
}
