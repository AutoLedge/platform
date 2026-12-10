import type { ActionFunctionArgs } from "react-router";
import { toast } from "@/components/ui/toast";
import { queryClient } from "@/lib/query-client";
import { businessQuery } from "@/queries/businesses";
import { saveBusinessDetails } from "@/routes/onboarding/onboarding-loaders";

export type SettingsActionData = { error: string } | { saved: true };

export async function settingsAction({ request, params }: ActionFunctionArgs): Promise<SettingsActionData> {
  const businessId = params.businessId!;
  const business = await queryClient.ensureQueryData(businessQuery(businessId));
  if (business.role !== "owner") return { error: "Only owners can change the business details." };

  const form = await request.formData();
  const error = await saveBusinessDetails(businessId, {
    name: String(form.get("name") ?? "").trim(),
    currency: String(form.get("currency") ?? ""),
  });
  if (error) return { error };
  toast.add({ type: "success", title: "Business details saved" });
  return { saved: true };
}
