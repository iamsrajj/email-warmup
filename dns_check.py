"""
Quick sanity check that your sending domain has the DNS records
Resend needs (SPF, DKIM, DMARC). Run this BEFORE starting warmup —
warming up a domain with broken auth records is pointless, it'll
get flagged regardless of ramp pace.

Usage: python dns_check.py yourdomain.com
"""
import sys
import dns.resolver


def check_txt(domain, prefix_filter=None):
    try:
        answers = dns.resolver.resolve(domain, "TXT")
        records = [r.to_text().strip('"') for r in answers]
        if prefix_filter:
            records = [r for r in records if r.startswith(prefix_filter)]
        return records
    except Exception:
        return []


def main():
    if len(sys.argv) < 2:
        print("Usage: python dns_check.py yourdomain.com")
        return
    domain = sys.argv[1]

    print(f"Checking DNS for {domain}\n")

    spf = check_txt(domain, "v=spf1")
    print("SPF:", spf[0] if spf else "NOT FOUND — add a TXT record with v=spf1 ... (Resend's setup page gives the exact value for your domain)")

    dmarc = check_txt(f"_dmarc.{domain}", "v=DMARC1")
    print("DMARC:", dmarc[0] if dmarc else "NOT FOUND — add a TXT record at _dmarc." + domain)

    # Resend's DKIM selector is typically 'resend._domainkey' — check the
    # exact selector shown in your Resend dashboard's domain settings.
    dkim = check_txt(f"resend._domainkey.{domain}")
    print("DKIM (resend._domainkey):", dkim[0][:60] + "..." if dkim else
          "NOT FOUND (or different selector) — check Resend dashboard for your exact DKIM host/value")

    print("\nAll three should be green before you start sending real volume.")


if __name__ == "__main__":
    main()
