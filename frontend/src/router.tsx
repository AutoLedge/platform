import type { ComponentType } from "react";
import { createBrowserRouter } from "react-router";
import { requireAuth, requireGuest } from "./lib/auth";
import LoadingScreen from "@/components/loading-screen";
import ErrorPage, { PageErrorBoundary } from "@/routes/error-page";
import Login, { loginAction } from "@/routes/auth/login";
import Signup, { signupAction } from "@/routes/auth/signup";
import { logoutAction } from "@/routes/auth/logout";
import { dashboardLoader, type RouteHandle } from "@/routes/shell/dashboard-loaders";
import { businessLoader } from "@/routes/business-loader";
import { homeLoader } from "@/routes/home/home-loader";
import {
  createBusinessAction,
  onboardingBanksLoader,
  requireOwnerLoader,
  updateBusinessAction,
} from "@/routes/onboarding/onboarding-loaders";
import { transactionsLoader } from "@/routes/transactions/transactions-loaders";
import { invoicesLoader } from "@/routes/invoices/invoices-loaders";
import { createInvoiceAction, invoiceAction, invoiceLoader, invoiceShouldRevalidate } from "@/routes/invoices/invoice-actions";
import { connectionsLoader } from "@/routes/connections/connections-loaders";
import { plaidRouteAction } from "@/routes/connections/plaid-actions";
import { overviewLoader } from "@/routes/overview/overview-loaders";
import { reconciliationRouteAction } from "@/routes/reconciliation/reconciliation-actions";
import { reconciliationLoader } from "@/routes/reconciliation/reconciliation-loaders";
import { pageModules } from "@/routes/shell/page-modules";
import { settingsAction } from "@/routes/settings/settings-actions";

/**
 * Code-splitting: the shell and every page component load on demand, so the sign-in pages don't
 * download the app and each page brings its own libraries (e.g. the calendar on Transactions).
 * Loaders and actions stay in this bundle, so React Router fetches a page's code and its data
 * in parallel; the shell also preloads every page chunk when idle (page-modules.ts).
 */
const lazyComponent = (load: () => Promise<{ default: ComponentType }>) => ({
  Component: async () => (await load()).default,
});

export const router = createBrowserRouter([
  {
    HydrateFallback: LoadingScreen,
    ErrorBoundary: ErrorPage, // catches errors from every route below, plus unknown URLs
    children: [
      // ── Unprotected: only for signed-out users (in the main bundle: they're the entry pages) ──
      {
        middleware: [requireGuest],
        children: [
          { path: "/login", Component: Login, action: loginAction },
          { path: "/signup", Component: Signup, action: signupAction }
        ],
      },

      // ── Always reachable ──
      { path: "/logout", action: logoutAction },

      // ── Development only: styled shadcn components with sample content. Stripped from production builds. ──
      ...(import.meta.env.DEV
        ? [{ path: "/dev/components", lazy: lazyComponent(() => import("@/routes/dev-components/dev-components")) }]
        : []),

      // ── Protected ──
      {
        middleware: [requireAuth],
        lazy: lazyComponent(pageModules.dashboardLayout),
        loader: dashboardLoader,
        children: [
          // `/` decides where the user goes: their business, a picker, or the choose page.
          { index: true, lazy: lazyComponent(pageModules.home), loader: homeLoader, handle: { title: "Businesses" } satisfies RouteHandle },

          // Onboarding step 1, create mode: creates the business. Reachable with or without a business
          // (it's how a second one is made). Steps 2 and 3 live under the business, below.
          { path: "onboarding/business", lazy: lazyComponent(pageModules.onboardingBusiness), action: createBusinessAction, handle: { title: "New business" } satisfies RouteHandle },

          // Every business page carries its business in the URL. No top-level aliases.
          {
            path: "b/:businessId",
            loader: businessLoader, // 404 → "Not found" inside the shell
            ErrorBoundary: PageErrorBoundary,
            children: [
              { index: true, lazy: lazyComponent(pageModules.overview), loader: overviewLoader, handle: { title: "Overview" } satisfies RouteHandle },
              { path: "reconciliation", lazy: lazyComponent(pageModules.reconciliation), loader: reconciliationLoader, action: reconciliationRouteAction, handle: { title: "Reconciliation" } satisfies RouteHandle },
              // Both lists match and unmatch through the same action (Find match, the row menu).
              { path: "transactions", lazy: lazyComponent(pageModules.transactions), loader: transactionsLoader, action: reconciliationRouteAction, handle: { title: "Transactions" } satisfies RouteHandle },
              {
                path: "invoices",
                lazy: lazyComponent(pageModules.invoices),
                loader: invoicesLoader,
                // The list route had no action; the sheet's child routes keep their own.
                action: reconciliationRouteAction,
                handle: { title: "Invoices" } satisfies RouteHandle,
                // The create / edit sheet opens over the list, which stays rendered behind it.
                children: [
                  { path: "new", lazy: lazyComponent(pageModules.invoiceSheet), action: createInvoiceAction, handle: { title: "Invoices" } satisfies RouteHandle },
                  { path: ":invoiceId", lazy: lazyComponent(pageModules.invoiceSheet), loader: invoiceLoader, action: invoiceAction, shouldRevalidate: invoiceShouldRevalidate, handle: { title: "Invoices" } satisfies RouteHandle },
                ],
              },
              { path: "connections", lazy: lazyComponent(pageModules.connections), loader: connectionsLoader, action: plaidRouteAction, handle: { title: "Connections" } satisfies RouteHandle },
              { path: "settings", lazy: lazyComponent(pageModules.settings), action: settingsAction, handle: { title: "Settings" } satisfies RouteHandle },

              // Onboarding for an existing business: owners only (others go to the dashboard).
              // No component: the parent only renders its <Outlet />.
              {
                path: "onboarding",
                loader: requireOwnerLoader,
                children: [
                  { path: "business", lazy: lazyComponent(pageModules.onboardingBusiness), action: updateBusinessAction, handle: { title: "New business" } satisfies RouteHandle },
                  { path: "accounts", lazy: lazyComponent(pageModules.onboardingAccounts), loader: onboardingBanksLoader, action: plaidRouteAction, handle: { title: "New business" } satisfies RouteHandle },
                  { path: "review", lazy: lazyComponent(pageModules.onboardingReview), loader: onboardingBanksLoader, handle: { title: "New business" } satisfies RouteHandle },
                ],
              },
            ],
          },
        ],
      },
    ],
  },
]);
