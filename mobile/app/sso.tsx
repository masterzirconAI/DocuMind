import { useRouter } from "expo-router";
import { useEffect } from "react";
import { useSession } from "@/session";

/**
 * Android may also open the app on doctasens://sso. The sign-in screen that started the flow handles the answer: go
 * back to it, so that a refusal is explained there. It is also where the router lands when signed out.
 */
export default function Sso() {
  const router = useRouter();
  const open = useSession((s) => !!s.session && s.unlocked);
  useEffect(() => {
    if (router.canGoBack()) router.back();
    else router.replace(open ? "/" : "/sign-in");
  }, [router, open]);
  return null;
}
