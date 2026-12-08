import { redirect, type ActionFunctionArgs, type LoaderFunctionArgs } from "react-router";
import { ApiError, apiErrorMessage, apiFetch, type Schemas } from "@/lib/api";
import { queryClient } from "@/lib/query-client";
import { businessKeys, businessQuery } from "@/queries/businesses";
import { plaidItemsQuery } from "@/queries/plaid";

// Onboarding: step 1 creates the business (`/onboarding/business`); from then on every step
// lives under it (`/b/:businessId/onboarding/...`) and uses the route's business id.

export const MAX_BUSINESS_NAME = 200;

/** Where step 1 in edit mode continues to. Allow-listed: never a path taken from the URL. */
function nextStep(request: Request): "accounts" | "review" {
  return new URL(request.url).searchParams.get("next") === "review" ? "review" : "accounts";
}

async function readNameForm(request: Request) {
  const form = await request.formData();
  return {
    name: String(form.get("name") ?? "").trim(),
    exit: form.get("intent") === "exit",
  };
}

/** Client validation already ran; this repeats it so a bad submit never reaches the API. */
function invalidName(name: string): string | null {
  if (!name) return "Enter a business name";
  if (name.length > MAX_BUSINESS_NAME) return `Use ${MAX_BUSINESS_NAME} characters or fewer`;
  return null;
}

// `/b/:businessId/onboarding/*`: setup is for the owner. A convenience only: the API's 403 is
// the real boundary. The business loader above has already returned 404 for non-members.
export async function requireOwnerLoader({ params }: LoaderFunctionArgs) {
  const businessId = params.businessId!;
  const business = await queryClient.ensureQueryData(businessQuery(businessId));
  if (business.role !== "owner") throw redirect(`/b/${businessId}`);
  return null;
}

// Steps 2 and 3 list the business's connected banks and their accounts.
export async function onboardingBanksLoader({ params }: LoaderFunctionArgs) {
  await queryClient.ensureQueryData(plaidItemsQuery(params.businessId!));
  return null;
}

// Step 1, create mode: the only place onboarding creates a business.
export async function createBusinessAction({ request }: ActionFunctionArgs) {
  const { name, exit } = await readNameForm(request);
  const error = invalidName(name);
  if (error) return { error };

  let business: Schemas["BusinessResponse"];
  try {
    business = await apiFetch<Schemas["BusinessResponse"]>("/businesses", {
      method: "POST",
      // No currency yet: the API's default (CAD). The step's currency choice arrives in N25.4.
      json: { name } satisfies Omit<Schemas["BusinessCreate"], "currency">,
    });
  } catch (error) {
    // Validation problems stay on the page; anything else goes to the error page.
    if (error instanceof ApiError && error.status === 422) return { error: apiErrorMessage(error) };
    throw error;
  }

  await queryClient.invalidateQueries({ queryKey: businessKeys.all });
  throw redirect(exit ? `/b/${business.id}` : `/b/${business.id}/onboarding/accounts`);
}

// Step 1, edit mode: rename only when the name changed.
export async function updateBusinessAction({ request, params }: ActionFunctionArgs) {
  const businessId = params.businessId!;
  const { name, exit } = await readNameForm(request);
  const error = invalidName(name);
  if (error) return { error };

  const current = await queryClient.ensureQueryData(businessQuery(businessId));
  if (name !== current.name) {
    try {
      await apiFetch<Schemas["BusinessResponse"]>(`/businesses/${encodeURIComponent(businessId)}`, {
        method: "PATCH",
        json: { name } satisfies Schemas["BusinessUpdate"],
      });
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) return { error: apiErrorMessage(error) };
      throw error;
    }
    await queryClient.invalidateQueries({ queryKey: businessKeys.all });
  }

  throw redirect(exit ? `/b/${businessId}` : `/b/${businessId}/onboarding/${nextStep(request)}`);
}
