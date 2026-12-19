import json, urllib.request as u

ACC = "32872a359d456d4c835aeb1ebdc71542"
WORKER = "ishtryemta-live"
PROPERTY = "567235638"

key = json.load(open("/tmp/k.json"))
token = open("/tmp/cf").read().strip()

pairs = [
    ("GA4_SA_EMAIL", key["client_email"]),
    ("GA4_SA_KEY", key["private_key"]),
    ("GA4_PROPERTY", PROPERTY),
]

for name, value in pairs:
    body = json.dumps({"name": name, "text": value, "type": "secret_text"}).encode()
    req = u.Request(
        "https://api.cloudflare.com/client/v4/accounts/%s/workers/scripts/%s/secrets" % (ACC, WORKER),
        data=body,
        method="PUT",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    try:
        res = json.load(u.urlopen(req))
        print(name, "ok" if res.get("success") else res)
    except Exception as exc:
        print(name, "FAILED", str(exc)[:200])
