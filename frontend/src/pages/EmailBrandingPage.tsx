import { Mail } from "lucide-react";
import { PageHeader } from "@/components/ui/primitives";
import { EmailBrandingPanel } from "@/features/branding/EmailBrandingPanel";

export default function EmailBrandingPage() {
  return (
    <>
      <PageHeader title="E-mails & logo" icon={Mail} description="Les e-mails envoyés par votre organisation portent son nom et son logo." />
      <EmailBrandingPanel mode="tenant" canManage />
    </>
  );
}
