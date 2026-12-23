import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mockPush = vi.fn();
const mockReplace = vi.fn();
const mockRefresh = vi.fn();
let currentSearchParams = new URLSearchParams();
let currentSession: { user: { id: string; is_anonymous: boolean }; access_token: string } | null = null;

const mockResetPasswordForEmail = vi.fn();
const mockUpdateUser = vi.fn();
const mockSignInWithPassword = vi.fn();
const mockSignUp = vi.fn();
const mockCreateOrder = vi.fn();

vi.mock("next/navigation", () => ({
  usePathname: () => "/pricing",
  useRouter: () => ({ replace: mockReplace, push: mockPush, refresh: mockRefresh }),
  useSearchParams: () => currentSearchParams,
}));

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock("@/lib/supabase/client", () => ({
  getSupabaseBrowser: () => ({
    auth: {
      getSession: async () => ({ data: { session: currentSession } }),
      resetPasswordForEmail: (...args: unknown[]) => mockResetPasswordForEmail(...args),
      updateUser: (...args: unknown[]) => mockUpdateUser(...args),
      signInWithPassword: (...args: unknown[]) => mockSignInWithPassword(...args),
      signUp: (...args: unknown[]) => mockSignUp(...args),
    },
  }),
}));

vi.mock("@/services/billing", () => ({
  billingApi: {
    getPackages: vi.fn(async () => ({
      packages: [
        { code: "single", name: "Single", credits: 1, amount_paise: 14900, price_inr: 149, popular: false, description: "" },
        { code: "pro", name: "Pro", credits: 8, amount_paise: 69900, price_inr: 699, popular: true, description: "" },
      ],
      interview_costs: { "10": 1, "20": 2, "30": 3, "45": 5 },
      payments_enabled: true,
    })),
    getBalance: vi.fn(async () => ({ balance: 0, is_guest: false, is_admin: false })),
    createOrder: (...args: unknown[]) => mockCreateOrder(...args),
  },
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    api: vi.fn(async () => ({})),
  };
});

import { SignInForm, SignUpForm } from "@/components/auth/auth-form";
import { ForgotPasswordForm } from "@/components/auth/forgot-password-form";
import { ResetPasswordForm } from "@/components/auth/reset-password-form";
import { PasswordInput } from "@/components/ui/password-input";
import { env } from "@/lib/env";
import PricingPage from "@/app/pricing/page";

describe("PasswordInput", () => {
  it("toggles visibility between password and text", async () => {
    render(<PasswordInput aria-label="Password" placeholder="Enter password" />);
    const input = screen.getByLabelText("Password");
    expect(input).toHaveAttribute("type", "password");

    const showBtn = screen.getByRole("button", { name: "Show password" });
    await userEvent.click(showBtn);
    expect(input).toHaveAttribute("type", "text");
    expect(screen.getByRole("button", { name: "Hide password" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Hide password" }));
    expect(input).toHaveAttribute("type", "password");
  });
});

describe("Auth forms & Password recovery", () => {
  const originalSiteKey = env.turnstileSiteKey;

  beforeEach(() => {
    vi.clearAllMocks();
    currentSearchParams = new URLSearchParams();
    currentSession = null;
    (env as { turnstileSiteKey: string }).turnstileSiteKey = "";
  });

  afterEach(() => {
    (env as { turnstileSiteKey: string }).turnstileSiteKey = originalSiteKey;
  });

  it("ForgotPasswordForm always shows the same generic success message on success or non-rate-limit error", async () => {
    mockResetPasswordForEmail.mockResolvedValueOnce({ error: null });
    const { unmount } = render(<ForgotPasswordForm />);

    await userEvent.type(screen.getByLabelText(/email/i), "alice@example.com");
    await userEvent.click(screen.getByRole("button", { name: /send reset link/i }));

    expect(mockResetPasswordForEmail).toHaveBeenCalledWith(
      "alice@example.com",
      expect.objectContaining({ redirectTo: expect.stringContaining("/auth/callback?next=/reset-password") }),
    );
    expect(
      await screen.findByText(/If an account exists for that email, we've sent a reset link\. Check your inbox and spam folder\./i),
    ).toBeInTheDocument();
    unmount();

    mockResetPasswordForEmail.mockResolvedValueOnce({ error: { message: "User not found" } });
    render(<ForgotPasswordForm />);
    await userEvent.type(screen.getByLabelText(/email/i), "unknown@example.com");
    await userEvent.click(screen.getByRole("button", { name: /send reset link/i }));

    expect(
      await screen.findByText(/If an account exists for that email, we've sent a reset link\. Check your inbox and spam folder\./i),
    ).toBeInTheDocument();
  });

  it("ForgotPasswordForm shows rate-limit error via authErrorMessage", async () => {
    mockResetPasswordForEmail.mockResolvedValueOnce({ error: { message: "Email rate limit exceeded" } });
    render(<ForgotPasswordForm />);

    await userEvent.type(screen.getByLabelText(/email/i), "alice@example.com");
    await userEvent.click(screen.getByRole("button", { name: /send reset link/i }));

    expect(await screen.findByText("Too many attempts. Wait a minute and try again.")).toBeInTheDocument();
  });

  it("ResetPasswordForm shows expired link message when no session exists", async () => {
    currentSession = null;
    render(<ResetPasswordForm />);

    expect(await screen.findByText("This reset link has expired. Request a new one.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /request a new link/i })).toHaveAttribute("href", "/forgot-password");
  });

  it("SignInForm renders Forgot password link, inline blur validation, and email query preservation", async () => {
    render(<SignInForm />);
    const emailInput = screen.getByLabelText(/email/i);
    await userEvent.type(emailInput, "notanemail");
    await userEvent.tab();

    expect(await screen.findByText("Enter a valid email address")).toBeInTheDocument();

    await userEvent.clear(emailInput);
    await userEvent.type(emailInput, "bob@example.com");
    expect(screen.getByRole("link", { name: /forgot password\?/i })).toHaveAttribute(
      "href",
      "/forgot-password?email=bob%40example.com",
    );
  });

  it("SignUpForm displays password rules and Terms/Privacy links", () => {
    render(<SignUpForm />);
    expect(screen.getByText(/At least 8 characters/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Terms of Service" })).toHaveAttribute("href", "/terms");
    expect(screen.getByRole("link", { name: "Privacy Policy" })).toHaveAttribute("href", "/privacy");
  });
});

describe("Pricing ?pack= selection and credit copy", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    currentSession = null;
    // @ts-expect-error clear test mock
    delete window.Cashfree;
  });

  it("highlights ?pack=pro when signed out and keeps pack in Sign up to buy links", async () => {
    currentSearchParams = new URLSearchParams("pack=pro");
    render(<PricingPage />);

    expect(
      await screen.findByText("1 credit = 10 minutes of interview. A 20-minute interview uses 2 credits."),
    ).toBeInTheDocument();
    expect(await screen.findByText(/8 credits \(8 × 10-minute interviews\)/i)).toBeInTheDocument();

    const proHeading = screen.getByRole("heading", { name: "Pro" });
    const proCard = proHeading.closest("[data-selected='true']");
    expect(proCard).not.toBeNull();
    expect(mockCreateOrder).not.toHaveBeenCalled();

    const links = screen.getAllByRole("link", { name: "Sign up to buy" });
    expect(links.some((l) => l.getAttribute("href") === "/signup?next=%2Fpricing%3Fpack%3Dpro")).toBe(true);
  });

  it("auto-starts checkout once when ?pack=pro is present and user is signed in", async () => {
    currentSearchParams = new URLSearchParams("pack=pro");
    currentSession = { user: { id: "u1", is_anonymous: false }, access_token: "tok" };
    const mockCheckout = vi.fn();
    // @ts-expect-error test mock
    window.Cashfree = vi.fn(() => ({ checkout: mockCheckout }));
    mockCreateOrder.mockResolvedValue({
      order_id: "ord_pro",
      cf_order_id: "cf_pro",
      payment_session_id: "sess_pro",
      mode: "sandbox",
    });

    render(<PricingPage />);

    await waitFor(() => {
      expect(mockCreateOrder).toHaveBeenCalledTimes(1);
      expect(mockCreateOrder).toHaveBeenCalledWith("pro");
      expect(mockCheckout).toHaveBeenCalledWith(expect.objectContaining({ paymentSessionId: "sess_pro" }));
    });
  });
});
