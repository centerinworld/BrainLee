#!/usr/bin/env python3
"""Send the closed-net news delta once per KST weekday."""
from __future__ import annotations
import argparse, hashlib, json, logging, os, shutil, smtplib, tarfile
import sys
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo
if __package__:
    from .export_delta import export_delta
else:
    # Support the documented ``python scripts/closed_net/send_daily_bundle.py`` entrypoint.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from scripts.closed_net.export_delta import export_delta

KST = ZoneInfo("Asia/Seoul")
REQUIRED = ("NEWS_MAIL_TO", "NEWS_MAIL_FROM", "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_STARTTLS")
logger = logging.getLogger(__name__)

def _tar(bundle: Path, dest: Path, limit: int) -> list[Path]:
    """One tar if it fits; otherwise several STANDALONE tars (each extracts by itself).

    Every part has the same top folder (bundle.name): extract all parts into one place and the
    folder is complete. Files bigger than the limit are cut on line boundaries into NAME.partNNN
    (join with: cat NAME.part* > NAME); the part holding them also carries JOIN_INSTRUCTIONS.txt.
    """
    tar = dest / (bundle.name + ".tar")
    with tarfile.open(tar, "w") as tf: tf.add(bundle, arcname=bundle.name)
    if tar.stat().st_size <= limit: return [tar]
    tar.unlink()
    budget = max(limit - 512 * 1024, limit // 2)  # headroom for tar headers/padding
    work = dest / (bundle.name + "-split"); shutil.rmtree(work, ignore_errors=True); work.mkdir(parents=True)
    items: list[tuple[Path, str, int]] = []  # (source file, name inside bundle, size)
    cut = False
    for f in sorted(x for x in bundle.rglob("*") if x.is_file()):
        rel = f.relative_to(bundle).as_posix(); size = f.stat().st_size
        if size <= budget: items.append((f, rel, size)); continue
        cut = True; n = 1
        with f.open("rb") as src:
            while True:
                buf = src.readlines(budget)
                if not buf: break
                data = b"".join(buf)
                if len(data) > budget:  # single line longer than budget: hard cut
                    data = data[:budget]; src.seek(src.tell() - (len(b"".join(buf)) - budget))
                q = work / f"{len(items)}_{n}.chunk"; q.write_bytes(data)
                _rp = Path(rel); items.append((q, _rp.with_name(f"{_rp.stem}.part{n:03d}{_rp.suffix}").as_posix(), len(data))); n += 1  # keep the real extension (Secure Gate flags extension/content mismatch)
    groups: list[list[tuple[Path, str, int]]] = [[]]; used = 0
    for it in sorted(items, key=lambda t: -t[2]):
        if used + it[2] > budget and groups[-1]: groups.append([]); used = 0
        groups[-1].append(it); used += it[2]
    if cut:
        note = work / "JOIN_INSTRUCTIONS.txt"
        note.write_text("Some files were cut into NAME.part001.EXT, NAME.part002.EXT ... (same extension as the original, cut on line boundaries). "
                        "Extract every part tar into the same folder, then for each NAME.EXT run: cat NAME.part*.EXT > NAME.EXT  (then delete the .part files).\n")
        groups[0].append((note, "JOIN_INSTRUCTIONS.txt", note.stat().st_size))
    total = len(groups); parts = []
    for i, g in enumerate(groups, 1):
        pp = dest / f"{bundle.name}-part{i}of{total}.tar"
        with tarfile.open(pp, "w") as tf:
            for src, name, _ in g: tf.add(src, arcname=f"{bundle.name}/{name}")
        parts.append(pp)
    shutil.rmtree(work, ignore_errors=True)
    return parts

def send_daily(db, out, watermark, now=None, smtp_factory=smtplib.SMTP, send=False):
    now=now or datetime.now(KST); day=now.date().isoformat(); state=Path(out)/"state"/"send_state.json"; state.parent.mkdir(parents=True,exist_ok=True)
    st=json.loads(state.read_text()) if state.exists() else {}
    if now.weekday() >= 5 or st.get("idempotency_key")==day: return {"status":"skip","reason":"weekend_or_duplicate"}
    missing=[x for x in REQUIRED if not os.environ.get(x)]
    if missing:
        logger.warning("missing mail environment: %s", ",".join(missing))
        return {"status":"skip","reason":"missing_env:"+','.join(missing)}
    wm=Path(watermark); previous=wm.read_text() if wm.exists() else ""
    from datetime import timedelta
    bundle=export_delta(db,out,watermark,min_created=(now-timedelta(days=int(os.environ.get('NEWS_MAIL_MAX_AGE_DAYS','3')))).isoformat())
    m=json.loads((bundle/"manifest.json").read_text()); mb=os.environ.get("NEWS_MAIL_MAX_MB","").strip(); limit=int(float(mb or 13)*1024*1024)  # default 13MB per mail (Naver rejects bigger); parts are standalone tars
    parts=_tar(bundle,Path(out),limit); digest=hashlib.sha256(b''.join(p.read_bytes() for p in parts)).hexdigest()
    subject=f"[뉴스 반입] {day} ({sum(m['row_counts'].values())}건, {m['watermark_from']}~{m['watermark_to']})"
    body="건수: " + ", ".join(f"{k}={v}" for k,v in m["row_counts"].items()) + f"\n번들 sha256: {digest}"
    def _send(plist):
        for part in plist:
            msg=EmailMessage(); msg["To"]=os.environ["NEWS_MAIL_TO"]; msg["From"]=os.environ["NEWS_MAIL_FROM"]; msg["Subject"]=subject; msg.set_content(body+f"\n첨부: {part.name}")
            msg.add_attachment(part.read_bytes(), maintype="application", subtype="x-tar", filename=part.name)
            port=int(os.environ["SMTP_PORT"]); factory=smtplib.SMTP_SSL if (port==465 and smtp_factory is smtplib.SMTP) else smtp_factory  # 465 = implicit SSL
            with factory(os.environ["SMTP_HOST"],port,timeout=300) as smtp:
                if os.environ.get("SMTP_STARTTLS","0").lower() in ("1","true","yes"): smtp.starttls()
                smtp.login(os.environ["SMTP_USER"],os.environ["SMTP_PASSWORD"]); smtp.send_message(msg)
    try:
        try: _send(parts)
        except smtplib.SMTPResponseException as e:
            # only if the provider itself rejects an oversized single mail: fall back to split parts
            if len(parts)==1 and e.smtp_code in (552,554,522,452) and not mb:
                logger.warning("single tar rejected by SMTP (%s); splitting", e.smtp_code)
                parts[0].unlink(missing_ok=True); parts=_tar(bundle,Path(out),13*1024*1024); _send(parts)
            else: raise
    except Exception:
        wm.write_text(previous); raise
    st={"last_success":now.isoformat(),"idempotency_key":day,"bundle_sha256":digest}; state.write_text(json.dumps(st,indent=2)+"\n")
    if os.environ.get("NEWS_MAIL_KEEP_FILES","0").lower() not in ("1","true","yes"):  # sent: do not keep bundle/tar copies on disk
        import shutil
        for p_ in parts: p_.unlink(missing_ok=True)
        shutil.rmtree(bundle, ignore_errors=True)
        Path(str(bundle)+".tar").unlink(missing_ok=True)
    return {"status":"sent","bundle":str(bundle),"parts":[str(p) for p in parts],"counts":m["row_counts"],"sha256":digest}

def main():
    p=argparse.ArgumentParser(); p.add_argument("--db"); p.add_argument("--out",required=True); p.add_argument("--since-watermark",required=True); p.add_argument("--send",action="store_true"); a=p.parse_args()
    if not a.send: print(json.dumps({"status":"dry-run","send_with":"--send"})); return
    print(json.dumps(send_daily(a.db,a.out,a.since_watermark),ensure_ascii=False))
if __name__ == "__main__": main()
