"""Public page documenting the REST API (/api-rest): authentication by API key, ingestion endpoints (documents, référentiels,
both), reading endpoints, webhooks, errors, limits — with curl, Python and JavaScript examples."""
from __future__ import annotations

from html import escape

API = "https://api.doctasensai.zirconai.fr/api/v1"

SECTIONS: list[tuple[str, str, str]] = []  # (id, title, html)


def code(lang: str, text: str) -> str:
    return (f'<div class="code"><div class="code-bar"><span>{escape(lang)}</span><button type="button" class="copy">Copier</button></div>'
            f'<pre><code>{escape(text.strip())}</code></pre></div>')


def endpoint(method: str, path: str, perm: str, what: str) -> str:
    return (f'<p class="ep"><span class="m m-{method.lower()}">{method}</span><code>{escape(path)}</code>'
            f'<span class="perm">droit : {escape(perm)}</span></p><p>{what}</p>')


def params(rows: list[tuple[str, str, str]]) -> str:
    body = "".join(f"<tr><td><code>{escape(a)}</code></td><td>{escape(b)}</td><td>{c}</td></tr>" for a, b, c in rows)
    return f'<div class="tbl"><table><thead><tr><th>Champ</th><th>Type</th><th>Description</th></tr></thead><tbody>{body}</tbody></table></div>'


SECTIONS.append(("demarrer", "Démarrer en 3 étapes", f"""
<ol class="steps">
<li><strong>Créez une clé API</strong> — dans l'application : <em>Configuration → Intégrations → Clés API</em> (administrateur). Choisissez les droits de la clé,
par exemple <code>document:create</code>, <code>document:read</code>, <code>business_object:create</code>. La clé (<code>dmk_…</code>) n'est affichée qu'une fois.</li>
<li><strong>Appelez l'API</strong> avec l'en-tête <code>Authorization: Bearer dmk_…</code>. La clé agit avec les droits de la personne qui l'a créée, limités aux droits choisis.</li>
<li><strong>Lisez le schéma</strong> de votre organisation (<code>GET /ingest/schema</code>) pour connaître les codes des types de documents, des référentiels et de leurs champs.</li>
</ol>
<p>Adresse de base : <code>{API}</code>. Utilisez cette adresse directe pour l'envoi de fichiers : elle accepte des fichiers jusqu'à 100 Mo.
La documentation technique complète (OpenAPI, tous les points d'accès) est disponible sur <code>{API}/docs</code>.</p>
{code("curl", f'curl -H "Authorization: Bearer $DOCTASENS_KEY" {API}/ingest/schema')}
"""))

SECTIONS.append(("schema", "Lire le schéma", endpoint("GET", "/ingest/schema", "document:read",
    "Les types de documents et les référentiels actifs, avec leurs champs : nom technique, libellé, type, obligatoire, valeurs possibles, référentiel visé.")
    + code("Réponse (extrait)", """
{
  "document_types": [
    {"code": "facture_fournisseur", "name": "Facture fournisseur",
     "fields": [{"name": "numero", "label": "Numéro", "type": "text", "required": true, "values": null},
                {"name": "montant_ttc", "label": "Montant TTC", "type": "currency", "required": false, "values": null}]}
  ],
  "reference_types": [
    {"code": "fournisseur", "name": "Fournisseur", "fields": [{"name": "ville", "label": "Ville", "type": "text"}]}
  ]
}""")))

SECTIONS.append(("references", "Alimenter un référentiel", endpoint("POST", "/ingest/references", "business_object:create + business_object:update",
    "Crée ou met à jour jusqu'à 500 fiches (fournisseurs, clients, salariés, projets…) en une fois, rapprochées par leur <em>référence</em>. "
    "Une fiche en erreur est signalée sans bloquer les autres.")
    + params([("type", "texte", "Code du référentiel, ex. <code>fournisseur</code>"),
              ("items[].reference", "texte", "Clé métier unique dans le référentiel (code fournisseur, matricule…)"),
              ("items[].name", "texte", "Libellé affiché"),
              ("items[].attributes", "objet", "Valeurs des champs du référentiel, par nom technique"),
              ("items[].archived", "booléen", "Archiver la fiche (elle reste liée à ses documents)")])
    + code("curl", f"""
curl -X POST {API}/ingest/references \\
  -H "Authorization: Bearer $DOCTASENS_KEY" -H "Content-Type: application/json" \\
  -d '{{"type": "fournisseur", "items": [
        {{"reference": "F001", "name": "Atlas SA", "attributes": {{"ville": "Lyon"}}}},
        {{"reference": "F002", "name": "Beta Services"}}]}}'""")
    + code("Réponse", """
{"type": "fournisseur",
 "results": [{"reference": "F001", "id": "6f1c…", "action": "created"},
             {"reference": "F002", "id": "a93e…", "action": "updated"}],
 "errors": []}""")))

SECTIONS.append(("documents", "Importer un document", endpoint("POST", "/ingest/documents", "document:create",
    "Envoie un fichier avec, au choix, son type, ses métadonnées, son dossier, ses étiquettes et les fiches de référentiel auxquelles il se rapporte — "
    "en un seul appel. Le document est ensuite océrisé, indexé et, sans type indiqué, classé par l'IA. Format : <code>multipart/form-data</code>.")
    + params([("file", "fichier", "PDF, image, Word, Excel, texte… (100 Mo au plus)"),
              ("type", "texte", "Code du type de document. Absent : l'IA classe le document"),
              ("metadata", "JSON", "Objet <code>{nom_technique: valeur}</code> ; un champ inconnu est refusé"),
              ("references", "JSON", "Liste <code>[{type, reference, name?, role?}]</code> ; une fiche absente est créée si <code>name</code> est donné"),
              ("folder", "texte", "Chemin du dossier, créé s'il n'existe pas : <code>Comptabilité/Factures</code>"),
              ("title", "texte", "Titre (sinon le nom du fichier)"),
              ("tags", "texte", "Étiquettes séparées par des virgules"),
              ("external_id", "texte", "Votre identifiant, enregistré comme étiquette <code>ext:&lt;id&gt;</code> pour retrouver le document")])
    + code("curl", f"""
curl -X POST {API}/ingest/documents \\
  -H "Authorization: Bearer $DOCTASENS_KEY" \\
  -F file=@facture-F2026-77.pdf \\
  -F type=facture_fournisseur \\
  -F folder="Comptabilité/Factures fournisseurs" \\
  -F external_id=ERP-77 \\
  -F 'metadata={{"numero": "F-2026-77", "montant_ttc": "1200.00"}}' \\
  -F 'references=[{{"type": "fournisseur", "reference": "F001"}}]'""")
    + code("Python (requests)", f"""
import json, os, requests

API = "{API}"
headers = {{"Authorization": f"Bearer {{os.environ['DOCTASENS_KEY']}}"}}

with open("facture-F2026-77.pdf", "rb") as f:
    r = requests.post(f"{{API}}/ingest/documents", headers=headers, files={{"file": f}}, data={{
        "type": "facture_fournisseur",
        "folder": "Comptabilité/Factures fournisseurs",
        "metadata": json.dumps({{"numero": "F-2026-77", "montant_ttc": "1200.00"}}),
        "references": json.dumps([{{"type": "fournisseur", "reference": "F001"}}]),
        "external_id": "ERP-77",
    }})
r.raise_for_status()
print(r.json()["id"], r.json()["link"])""")
    + code("JavaScript (Node 18+)", f"""
import {{ readFile }} from "node:fs/promises";

const form = new FormData();
form.append("file", new Blob([await readFile("facture.pdf")]), "facture.pdf");
form.append("type", "facture_fournisseur");
form.append("metadata", JSON.stringify({{ numero: "F-2026-77", montant_ttc: "1200.00" }}));
form.append("references", JSON.stringify([{{ type: "fournisseur", reference: "F001" }}]));

const res = await fetch("{API}/ingest/documents", {{
  method: "POST", headers: {{ Authorization: `Bearer ${{process.env.DOCTASENS_KEY}}` }}, body: form,
}});
console.log(await res.json());""")
    + code("Réponse", """
{"id": "0b7d…", "title": "facture-F2026-77", "type": "facture_fournisseur", "status": "uploaded",
 "sha256": "9f2c…", "folder_id": "41aa…", "duplicate_of": null,
 "references": [{"id": "6f1c…", "role": "related"}],
 "metadata": {"numero": "F-2026-77", "montant_ttc": "1200.00"}, "link": "/documents/0b7d…"}""")
    + "<p><code>duplicate_of</code> indique un document identique déjà présent (même empreinte SHA-256) : le fichier est tout de même enregistré.</p>"))

SECTIONS.append(("versions", "Extraire, réintégrer, versions", "".join([
    "<p>Pour modifier un document depuis votre logiciel sans risque d'écrasement : extrayez-le (check-out), modifiez-le, puis réintégrez-le "
    "(check-in) avec le fichier modifié, qui devient une nouvelle version. Tant qu'il est extrait, personne d'autre ne peut le modifier. "
    "Le document est désigné par son identifiant ou par votre <code>external_id</code>. Au-delà de 48 h d'extraction (délai réglable par "
    "l'administrateur), le document est signalé en alerte à son créateur et aux personnes qui interviennent dessus.</p>",
    endpoint("GET", "/ingest/documents/{ref}", "document:read", "État du document (version courante, extraction, alerte) et historique des versions."),
    endpoint("POST", "/ingest/documents/{ref}/checkout", "document:update", "Extraire (verrouiller) le document. Refusé (409) s'il est déjà extrait par quelqu'un d'autre."),
    endpoint("POST", "/ingest/documents/{ref}/checkin", "document:update",
             "Réintégrer. Multipart facultatif : <code>file</code> (fichier modifié → nouvelle version) et <code>comment</code> (commentaire de version)."),
    endpoint("POST", "/ingest/documents/{ref}/versions", "document:update", "Ajouter une version sans extraction (refusé si un autre utilisateur détient l'extraction)."),
    code("curl", """
# 1. extraire
curl -X POST https://api.doctasensai.zirconai.fr/api/v1/ingest/documents/ERP-77/checkout \\
  -H "Authorization: Bearer $DOCTASENS_KEY"
# 2. réintégrer avec le fichier modifié
curl -X POST https://api.doctasensai.zirconai.fr/api/v1/ingest/documents/ERP-77/checkin \\
  -H "Authorization: Bearer $DOCTASENS_KEY" -F file=@facture-corrigee.pdf -F comment="Montant corrigé"
# 3. historique
curl https://api.doctasensai.zirconai.fr/api/v1/ingest/documents/ERP-77 -H "Authorization: Bearer $DOCTASENS_KEY"
"""),
    code("Réponse", """{"id": "…", "title": "Facture F-2026-77", "version": 2, "checked_out": false,
 "checked_out_by": null, "checkout_overdue": false, "alert_hours": 48,
 "versions": [{"version": 2, "comment": "Montant corrigé", "author": "ERP", "created_at": "…"},
              {"version": 1, "comment": null, "author": "ERP", "created_at": "…"}]}"""),
    "<p>Dans l'API générale, la liste des documents accepte aussi <code>GET /documents?checked_out=any|overdue|mine</code>.</p>",
])))

SECTIONS.append(("lire", "Rechercher et lire", "".join([
    endpoint("GET", "/documents?q=…&document_type_id=…&status=…&tag=…&page=1&page_size=50", "document:read",
             "Recherche plein texte (y compris dans le texte océrisé) avec filtres. <code>tag=ext:ERP-77</code> retrouve un document par votre identifiant."),
    endpoint("GET", "/documents/{id}", "document:read", "La fiche complète : type, statut, métadonnées et leur état de validation, étiquettes, versions."),
    endpoint("GET", "/documents/{id}/download", "document:download", "Le fichier (la copie protégée pour un type protégé)."),
    endpoint("PUT", "/documents/{id}/metadata", "document:update", "Modifier des métadonnées : <code>{\"values\": {...}, \"validate_fields\": []}</code>."),
    endpoint("GET", "/objects?object_type_id=…&q=…", "business_object:read", "Les fiches d'un référentiel."),
    code("curl", f'curl -H "Authorization: Bearer $DOCTASENS_KEY" "{API}/documents?tag=ext:ERP-77"')])))

SECTIONS.append(("webhooks", "Être prévenu (webhooks)", f"""
<p>Dans <em>Intégrations → Webhooks</em>, déclarez une adresse HTTPS et les événements voulus :
<code>document.uploaded</code>, <code>document.published</code>, <code>document.rejected</code>, <code>document.split</code>,
<code>workflow.approved</code>, <code>workflow.rejected</code>, <code>share.created</code>. Chaque envoi est un POST JSON avec les en-têtes
<code>x-documind-event</code>, <code>x-documind-delivery</code> et <code>x-documind-signature</code> (<code>t=&lt;horodatage&gt;,v1=&lt;HMAC-SHA256&gt;</code>).
Les échecs sont relancés 5 fois (30 s, 2 min, 10 min, 1 h, 6 h).</p>
{code("Python — vérifier la signature", '''
import hashlib, hmac, time

def verify(secret: str, body: bytes, header: str, tolerance: int = 300) -> bool:
    parts = dict(p.split("=", 1) for p in header.split(","))
    ts, sig = int(parts["t"]), parts["v1"]
    if abs(time.time() - ts) > tolerance:
        return False
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)''')}"""))

SECTIONS.append(("erreurs", "Erreurs et limites", """
<p>Toute erreur renvoie un JSON au même format, avec un code stable à tester dans votre programme :</p>
""" + code("Erreur", """
{"error": {"code": "unknown_fields", "message": "Champs inconnus pour « facture_fournisseur » : inconnu",
           "details": {"fields": ["inconnu"]}, "request_id": "5c0e…"}}""") + params([
    ("401", "non authentifié", "Clé absente, expirée ou révoquée"),
    ("403", "interdit", "La clé n'a pas le droit demandé, ou le module n'est pas activé pour l'organisation"),
    ("404", "introuvable", "<code>unknown_document_type</code>, <code>unknown_object_type</code>, <code>unknown_reference</code>"),
    ("409", "conflit", "Référence déjà utilisée, quota de stockage atteint, document extrait par un autre utilisateur (<code>checked_out</code>)"),
    ("422", "invalide", "<code>unknown_fields</code>, <code>invalid_json</code>, <code>type_required</code>, valeur hors liste"),
    ("429", "trop de requêtes", "Ralentissez : réessayez après le délai indiqué"),
]) + "<p>Chaque organisation est isolée : une clé ne voit jamais les codes, documents ou fiches d'une autre organisation. Chaque appel est tracé dans le journal d'audit.</p>"))

CSS = """
.api{display:grid;grid-template-columns:220px minmax(0,1fr);gap:40px;align-items:start}
.api nav.toc{position:sticky;top:16px;display:flex;flex-direction:column;gap:2px;flex:none;border-left:2px solid var(--line);padding-left:14px}
.api nav.toc a{color:var(--muted);text-decoration:none;font-size:.92rem;padding:4px 0}.api nav.toc a:hover{color:var(--a1)}
.api section{scroll-margin-top:16px}.api h2{font-size:1.5rem;padding-top:8px}
.ep{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin:22px 0 6px;max-width:none!important}
.ep code{font-size:.95rem;font-weight:600;word-break:break-all}
.m{font:600 .75rem/1 "IBM Plex Mono",ui-monospace,monospace;padding:5px 8px;border-radius:6px;color:#fff}
.m-get{background:#0e7490}.m-post{background:#15803d}.m-put{background:#b45309}.m-delete{background:#b91c1c}
.perm{font-size:.8rem;color:var(--muted);border:1px solid var(--line);border-radius:999px;padding:2px 10px}
.code{margin:14px 0;border-radius:10px;overflow:hidden;border:1px solid #1e293b;background:#0b1220;max-width:860px}
.code-bar{display:flex;justify-content:space-between;align-items:center;padding:6px 12px;background:#111a2e;color:#94a3b8;font-size:.78rem}
.code-bar button{background:none;border:1px solid #334155;color:#cbd5e1;border-radius:6px;padding:2px 10px;font:inherit;cursor:pointer}
.code pre{margin:0;padding:14px 16px;overflow-x:auto;color:#e2e8f0;font:.85rem/1.6 "IBM Plex Mono",ui-monospace,SFMono-Regular,monospace}
.tbl{overflow-x:auto;max-width:860px}.api table{border-collapse:collapse;width:100%;font-size:.9rem;margin:10px 0}
.api th,.api td{border-bottom:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}.api th{color:var(--muted);font-weight:600}
.api td code,.api p code,.api li code{background:#eef2ff;border-radius:4px;padding:1px 5px;font-size:.88em}
.steps li{margin:10px 0}
@media (max-width:900px){.api{grid-template-columns:1fr}.api nav.toc{position:static;flex-direction:row;flex-wrap:wrap;border-left:0;padding:0;gap:12px}}
"""


def body() -> str:
    toc = "".join(f'<a href="#{i}">{escape(t)}</a>' for i, t, _ in SECTIONS)
    secs = "".join(f'<section id="{i}" aria-labelledby="h-{i}"><h2 id="h-{i}">{escape(t)}</h2>{h}</section>' for i, t, h in SECTIONS)
    return f"""<div class="api"><nav class="toc" aria-label="Sommaire">{toc}</nav><div>{secs}</div></div>
<script>
document.querySelectorAll('.code .copy').forEach(function(b){{b.addEventListener('click',function(){{
  var t=b.closest('.code').querySelector('code').innerText;navigator.clipboard&&navigator.clipboard.writeText(t);b.textContent='Copié';
  setTimeout(function(){{b.textContent='Copier'}},1500);}})}});
</script>"""


PAGE = {
    "slug": "api-rest",
    "title": "API REST de Doctasens AI : importer documents, métadonnées et référentiels",
    "h1": "API REST : alimentez la GED depuis vos logiciels",
    "description": "Documentation de l'API REST de Doctasens AI : clé API, import de documents avec type et métadonnées, alimentation des référentiels, documents liés à des fiches, recherche, webhooks signés, erreurs. Exemples curl, Python et JavaScript.",
    "lead": "Envoyez des documents avec leur type et leurs métadonnées, alimentez vos référentiels (fournisseurs, clients, salariés…) et reliez les deux en un seul appel, depuis votre ERP, votre CRM ou un script.",
    "sections": [],
    "faq": [
        ("Faut-il un compte développeur ?", "Non : un administrateur de l'organisation crée une clé API dans Intégrations ; la clé agit avec ses droits, limités à ceux choisis."),
        ("Les documents envoyés par l'API sont-ils océrisés et classés ?", "Oui, comme ceux déposés à la main : OCR, extraction, classement par l'IA si aucun type n'est indiqué, indexation pour la recherche et Lina."),
        ("Comment éviter les doublons ?", "Passez votre identifiant dans external_id puis recherchez tag=ext:<id> avant l'envoi ; le champ duplicate_of signale aussi un fichier identique déjà présent."),
    ],
    "custom": body,
}
