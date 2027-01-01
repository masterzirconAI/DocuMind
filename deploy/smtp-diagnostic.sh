#!/usr/bin/env bash
# Filewit AI - peut-on envoyer les e-mails depuis ce serveur ? (lecture seule, rien n'est modifie)
# Verifie : IP publique, DNS inverse (PTR), port 25 sortant vers Gmail / Outlook, relais 587 / 465,
# SPF / DMARC / MX du domaine, et quelques listes noires.   bash smtp-diagnostic.sh [domaine]
DOMAIN="${1:-zirconai.fr}"
python3 - "$DOMAIN" <<'PY'
import json, socket, ssl, sys, urllib.request

domain = sys.argv[1]
ok_count, warn = 0, []

def line(status, label, detail=""):
    print(f"  [{status}] {label}" + (f" : {detail}" if detail else ""))

def doh(name, rtype):
    try:
        with urllib.request.urlopen(f"https://dns.google/resolve?name={name}&type={rtype}", timeout=8) as r:
            return [a["data"].strip('"') for a in json.load(r).get("Answer", []) if a.get("type") in (1, 12, 15, 16)]
    except Exception:
        return None

def banner(host, port, tls=False, timeout=8):
    try:
        s = socket.create_connection((host, port), timeout=timeout)
        if tls:
            s = ssl.create_default_context().wrap_socket(s, server_hostname=host)
        s.settimeout(timeout)
        data = s.recv(200).decode(errors="replace").strip()
        try:
            s.sendall(b"QUIT\r\n")
        except Exception:
            pass
        s.close()
        return True, data.splitlines()[0] if data else "(pas de banniere)"
    except Exception as e:
        return False, type(e).__name__ + (f" {e}" if str(e) else "")

print("=" * 64)
print(f" Diagnostic d'envoi d'e-mails - domaine {domain}")
print("=" * 64)

print("\n1. Adresse IP publique du serveur")
ip = None
for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
    try:
        ip = urllib.request.urlopen(url, timeout=8).read().decode().strip()
        break
    except Exception:
        continue
line("OK" if ip else "??", "IP publique", ip or "introuvable")

print("\n2. DNS inverse (PTR) - indispensable pour envoyer soi-meme")
if ip:
    try:
        ptr = socket.gethostbyaddr(ip)[0]
    except Exception:
        ptr = None
    if ptr:
        residential = any(k in ptr for k in ("dyn", "dsl", "pool", "adsl", "fibre", "ftth", "cable", "dhcp", "abo.", "box"))
        line("!!" if residential else "OK", "PTR", ptr + ("  (ressemble a une connexion residentielle)" if residential else ""))
        if residential: warn.append("PTR residentiel : Gmail/Outlook refusent souvent ces IP")
        elif domain not in ptr: warn.append(f"PTR ne correspond pas a {domain} (a regler chez le fournisseur de l'IP)")
    else:
        line("!!", "PTR", "aucun"); warn.append("Pas de DNS inverse (PTR) : les mails seront rejetes ou en spam")

print("\n3. Port 25 sortant (envoi direct vers les serveurs de messagerie)")
p25 = False
for host in ("gmail-smtp-in.l.google.com", "outlook-com.olc.protection.outlook.com", "mx1.mail.ovh.net"):
    ok, info = banner(host, 25)
    line("OK" if ok else "XX", f"{host}:25", info)
    p25 = p25 or ok
if not p25: warn.append("Port 25 sortant bloque : un serveur d'envoi interne ne pourra rien livrer (relais obligatoire)")

print("\n4. Relais SMTP (ports soumission, utilisables meme si le 25 est bloque)")
for host, port, tls in (("smtp-relay.brevo.com", 587, False), ("smtp-relay.brevo.com", 465, True), ("ssl0.ovh.net", 465, True)):
    ok, info = banner(host, port, tls)
    line("OK" if ok else "XX", f"{host}:{port}", info)

print(f"\n5. DNS du domaine {domain}")
mx = doh(domain, "MX"); spf = [t for t in (doh(domain, "TXT") or []) if t.startswith("v=spf1")]
dmarc = [t for t in (doh(f"_dmarc.{domain}", "TXT") or []) if t.lower().startswith("v=dmarc1")]
line("OK" if mx else "--", "MX", ", ".join(mx) if mx else "aucun")
line("OK" if spf else "!!", "SPF", spf[0] if spf else "absent")
line("OK" if dmarc else "!!", "DMARC", dmarc[0] if dmarc else "absent")
if not spf: warn.append("SPF absent")
if not dmarc: warn.append("DMARC absent")
for sel in ("brevo1._domainkey", "mail._domainkey", "default._domainkey"):
    d = doh(f"{sel}.{domain}", "TXT") or doh(f"{sel}.{domain}", "CNAME")
    if d: line("OK", f"DKIM {sel}", (d[0][:60] + "...") if len(d[0]) > 60 else d[0])

print("\n6. Listes noires (reputation de l'IP)")
if ip:
    rev = ".".join(reversed(ip.split(".")))
    for bl in ("bl.spamcop.net", "b.barracudacentral.org", "dnsbl.sorbs.net"):
        r = doh(f"{rev}.{bl}", "A")
        listed = bool(r) and any(x.startswith("127.") for x in r)
        line("!!" if listed else "OK", bl, "LISTEE" if listed else "non listee")
        if listed: warn.append(f"IP listee sur {bl}")

print("\n" + "=" * 64)
print(" CONCLUSION")
print("=" * 64)
if not p25 or any("PTR" in w for w in warn) or any("listee" in w for w in warn):
    print("  Serveur d'envoi interne : DECONSEILLE sur cette IP.")
    print("  -> Utilisez un relais (Brevo, port 587) dans Pilote > Envoi des e-mails.")
else:
    print("  Serveur d'envoi interne : POSSIBLE, a condition d'ajouter SPF, DKIM et DMARC.")
for w in warn:
    print(f"   - {w}")
PY
