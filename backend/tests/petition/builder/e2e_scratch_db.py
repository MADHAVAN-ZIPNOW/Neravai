"""Manual end-to-end check of the template builder through the real API and a real PostgreSQL schema.
Not collected by pytest (the name has no test_ prefix). It creates a throw-away database next to the dev one, runs every
endpoint against it, then drops it, so no dev data is touched. Run inside the api container:
  docker cp backend/tests lawyer-ai-api-1:/tmp/run/tests
  docker exec lawyer-ai-api-1 sh -c "cd /app && PYTHONPATH=/app:/tmp/run python /tmp/run/tests/petition/builder/e2e_scratch_db.py"
"""
import base64, io, json, os, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request, uuid
sys.path.insert(0, "/tmp/run")
import psycopg

base = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
admin_url = base.rsplit("/", 1)[0] + "/postgres"
scratch = base.rsplit("/", 1)[0] + "/lawyer_builder_scratch"
with psycopg.connect(admin_url, autocommit=True) as c:
    c.execute("DROP DATABASE IF EXISTS lawyer_builder_scratch")
    c.execute("CREATE DATABASE lawyer_builder_scratch")
try:
    env = dict(os.environ, DATABASE_URL=scratch)
    r = subprocess.run(["alembic", "upgrade", "head"], cwd="/app", env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-300:]
    os.environ.update(DATABASE_URL=scratch, TEMPLATE_STORAGE_ROOT="/tmp/scratch/templates", BUILDER_STORAGE_ROOT="/tmp/scratch/builds",
                      GENERATED_STORAGE_ROOT="/tmp/scratch/generated", APP_ENV="development", OLLAMA_BASE_URL="http://127.0.0.1:1")
    import uvicorn
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from tests.petition.builder.sample_petitions import ENGLISH_LINES
    from app.api.main import app

    threading.Thread(target=lambda: uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning"), daemon=True).start()
    for _ in range(60):
        try:
            urllib.request.urlopen("http://127.0.0.1:8765/openapi.json")
            break
        except Exception:
            time.sleep(0.5)
    token = base64.b64encode(f"{os.environ.get('DASHBOARD_USER', 'admin')}:{os.environ['DASHBOARD_PASSWORD']}".encode()).decode()

    class Resp:
        def __init__(self, code, body):
            self.status_code, self.text = code, body

        def json(self):
            return json.loads(self.text)

    class Client:
        def call(self, method, path, params=None, js=None, files=None):
            url = "http://127.0.0.1:8765" + path + ("?" + urllib.parse.urlencode(params) if params else "")
            headers, data = {"Authorization": "Basic " + token}, None
            if js is not None:
                data, headers["Content-Type"] = json.dumps(js).encode(), "application/json"
            if files:
                name, (fname, blob, ctype) = next(iter(files.items()))
                boundary = uuid.uuid4().hex
                head = f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{fname}"\r\nContent-Type: {ctype}\r\n\r\n'
                data = head.encode() + blob + f"\r\n--{boundary}--\r\n".encode()
                headers["Content-Type"] = "multipart/form-data; boundary=" + boundary
            try:
                with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=headers)) as resp:
                    return Resp(resp.status, resp.read().decode() or "null")
            except urllib.error.HTTPError as exc:
                return Resp(exc.code, exc.read().decode() or "null")

        def get(self, path, params=None):
            return self.call("GET", path, params)

        def post(self, path, json=None, files=None):
            return self.call("POST", path, js=json, files=files)

        def patch(self, path, json=None):
            return self.call("PATCH", path, js=json)

        def delete(self, path):
            return self.call("DELETE", path)

    client = Client()

    def make_docx(lines):
        d = Document()
        for text, centered in lines:
            if text.count(" | ") >= 3:
                continue
            p = d.add_paragraph(text)
            if centered:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        t = d.add_table(rows=3, cols=4)
        rows = [("S.No", "Date", "Document", "Original/Copy"), ("1", "15.01.2015", "Marriage invitation", "Original"),
                ("2", "20.03.2017", "Birth certificate", "Copy")]
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                t.cell(i, j).text = v
        b = io.BytesIO()
        d.save(b)
        return b.getvalue()

    def upload(data, name="petition.docx"):
        r = client.post("/api/template-builds", files={"file": (name, data, "application/octet-stream")})
        assert r.status_code == 202, (r.status_code, r.text)
        return r.json()["id"]

    def wait(bid, limit=240):
        t0 = time.time()
        while time.time() - t0 < limit:
            d = client.get(f"/api/template-builds/{bid}").json()
            if d["status"] not in ("queued", "running"):
                return d
            time.sleep(1)
        raise SystemExit("timeout")

    print("bad upload:", client.post("/api/template-builds", files={"file": ("x.pdf", b"not a pdf", "application/pdf")}).status_code)
    docx1 = make_docx(ENGLISH_LINES)
    b1 = upload(docx1)
    print("same file again returns same build:", upload(docx1) == b1)
    d = wait(b1)
    print("build1:", d["status"], d["confidence"], d["recommendation"], d["decision"], d["final_name"], d["final_version"], d["error_message"])
    print("  stages:", [(e["stage"], e["status"]) for e in d["events"]])
    print("  model:", d["report"]["stats"]["model"], "| facts removed:", d["report"]["stats"]["facts_removed"], "| fields:", d["report"]["stats"]["variables"])
    print("  checks:", [c["status"] for c in d["report"]["checks"]])
    r = client.post(f"/api/template-builds/{b1}/save", json={"status": "draft"})
    print("save1:", r.status_code, r.json() if r.status_code != 201 else {k: r.json()[k] for k in ("template_name", "version", "status", "counts")})
    tid1 = r.json().get("template_id")
    print("approve:", client.post(f"/api/templates/{tid1}/approve", json={}).json())
    print("approve again:", client.post(f"/api/templates/{tid1}/approve", json={}).status_code)
    print("source deleted:", not os.path.exists("/tmp/scratch/builds/%d" % b1))

    b2 = upload(docx1, "again.docx")
    d2 = wait(b2)
    print("duplicate:", d2["status"], d2["decision"], d2["report"]["match"]["similarity"], "| save without choosing:",
          client.post(f"/api/template-builds/{b2}/save", json={}).status_code)
    lines3 = list(ENGLISH_LINES)
    i = next(k for k, (t, _) in enumerate(lines3) if t.startswith("7."))
    lines3.insert(i, ("7A. The Petitioner submits that the Hon'ble Court has the power to grant interim maintenance and may order the "
                      "Respondent to pay it during the pendency of this petition.", False))
    b3 = upload(make_docx(lines3), "v2.docx")
    d3 = wait(b3)
    m = d3["report"]["match"]
    print("changed wording:", d3["status"], m["decision"], m["similarity"], m["changes"], d3["final_name"], d3["final_version"])
    pv = client.patch(f"/api/template-builds/{b3}", json={"decision": "new_variant", "variant_label": "With interim maintenance"})
    print("patch:", pv.status_code, pv.json().get("decision"), "| final:", client.get(f"/api/template-builds/{b3}").json()["final_name"])
    r = client.post(f"/api/template-builds/{b3}/save", json={"status": "draft"})
    print("save3:", r.status_code, r.json().get("template_name"), r.json().get("version"))
    b4 = upload(make_docx(lines3 + [("Extra closing line about costs of the petition.", False)]), "v3.docx")
    d4 = wait(b4)
    pv = client.patch(f"/api/template-builds/{b4}", json={"decision": "new_version", "base_template_id": tid1})
    print("patch v:", pv.status_code, pv.text[:100])
    r = client.post(f"/api/template-builds/{b4}/save", json={"status": "ready_for_legal_review"})
    print("save4:", r.status_code, r.json().get("template_name"), r.json().get("version"))
    b5 = upload(make_docx(lines3 + [("Another closing line about interim relief.", False)]), "v4.docx"); d5 = wait(b5)
    print("publish decision:", d5["decision"], "| publish duplicate:", client.post(f"/api/template-builds/{b2}/publish", json={}).status_code)
    r = client.post(f"/api/template-builds/{b5}/publish", json={}); print("publish:", r.status_code, r.json().get("template_name"), r.json().get("version"), r.json().get("status"))
    cat = client.get("/api/templates/catalog", params={"petition_type": "divorce_contested_cruelty"}).json()
    for v in cat["variants"]:
        print("catalog:", v["variant_key"], "|", v["label"], "|", [(x["version"], x["status"], x["is_latest"]) for x in v["versions"]])
    sel = client.post("/api/templates/select", json={"petition_type": "divorce_contested_cruelty", "jurisdiction": "Tamil Nadu", "language": "English"}).json()
    print("select:", sel["status"], [(t["template_name"], t["version"], t.get("variant_label"), t.get("older_versions")) for t in (sel.get("templates") or [sel.get("template")])])
    print("list total:", client.get("/api/template-builds").json()["total"], "| discard saved:", client.delete(f"/api/template-builds/{b1}").status_code,
          "| discard ready:", client.delete(f"/api/template-builds/{b2}").status_code)
finally:
    with psycopg.connect(admin_url, autocommit=True) as c:
        c.execute("DROP DATABASE IF EXISTS lawyer_builder_scratch WITH (FORCE)")
    print("scratch db dropped")
