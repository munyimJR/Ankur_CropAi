import { ServiceError } from "@/services/http";
import type { LocalizedText } from "@/services/types";

/** Where an error happened, so "unauthorized" can say the right thing. */
export type ErrorContext = "login" | "register" | "general";

/**
 * Turn any thrown value into a message a farmer can act on, in both languages.
 * Server-supplied detail is only used for validation errors (it is English-only).
 */
export function describeError(
  err: unknown,
  context: ErrorContext = "general",
): LocalizedText {
  if (!(err instanceof ServiceError)) {
    return {
      en: "Something went wrong. Please try again.",
      bn: "কিছু একটা ভুল হয়েছে। আবার চেষ্টা করুন।",
    };
  }
  switch (err.code) {
    case "network":
    case "timeout":
    case "unavailable":
      return {
        en: "Can't reach the Ankur server. Check your connection and try again.",
        bn: "অঙ্কুর সার্ভারে সংযোগ করা যাচ্ছে না। ইন্টারনেট দেখে আবার চেষ্টা করুন।",
      };
    case "unauthorized":
      return context === "login"
        ? { en: "Incorrect email or password.", bn: "ইমেল বা পাসওয়ার্ড ভুল।" }
        : {
            en: "Your session has ended. Please sign in again.",
            bn: "আপনার সেশন শেষ হয়েছে। আবার লগইন করুন।",
          };
    case "forbidden":
      return {
        en:
          context === "login"
            ? "This account is deactivated."
            : "You don't have permission to do that.",
        bn:
          context === "login"
            ? "এই অ্যাকাউন্টটি বন্ধ করা আছে।"
            : "এই কাজের অনুমতি আপনার নেই।",
      };
    case "conflict":
      return {
        en: "This email is already registered. Try signing in instead.",
        bn: "এই ইমেল আগে থেকেই নিবন্ধিত। লগইন করে দেখুন।",
      };
    case "rate_limited":
      return {
        en: "Too many attempts. Please wait a few minutes and try again.",
        bn: "অনেকবার চেষ্টা হয়েছে। কয়েক মিনিট অপেক্ষা করে আবার চেষ্টা করুন।",
      };
    case "invalid_input":
      return {
        en: err.message || "Some of the details are not valid.",
        bn: `তথ্যে সমস্যা আছে: ${err.message}`,
      };
    case "not_found":
      return {
        en: "We couldn't find that. It may have been removed.",
        bn: "এটি খুঁজে পাওয়া যায়নি। হয়তো মুছে ফেলা হয়েছে।",
      };
    default:
      return {
        en: "The server had a problem. Please try again in a moment.",
        bn: "সার্ভারে সমস্যা হয়েছে। একটু পরে আবার চেষ্টা করুন।",
      };
  }
}
