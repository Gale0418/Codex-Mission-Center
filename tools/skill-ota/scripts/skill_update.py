#!/usr/bin/env python3
"""Gale0418 Skill OTA v1. Read-only notices; explicit verified staging; scoped managed installs."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
import zipfile

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "skill-update.json"
MAX_BYTES = 256 * 1024 * 1024
MAX_FILES = 20000
DAY = 86400
WEEK = 7 * DAY
MARKER = ".skill-managed.json"
BUNDLE = ".skill-bundle.json"
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
VER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-(beta|dev)\.(0|[1-9]\d*))?$")
DIGEST_RE = re.compile(r"^sha256:([a-f0-9]{64})$")


def version_key(value):
    m = VER_RE.fullmatch(value)
    if not m:
        raise ValueError("expected X.Y.Z, X.Y.Z-beta.N, or X.Y.Z-dev.N")
    a,b,c,kind,num = m.groups()
    return int(a), int(b), int(c), {"dev":0,"beta":1,None:2}[kind], int(num or 0)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".ota-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def config(path=CONFIG):
    c = read_json(path)
    if c.get("schema") != 1 or not REPO_RE.fullmatch(c.get("repository","")):
        raise ValueError("invalid update manifest")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*",c.get("skill","")):
        raise ValueError("invalid skill name")
    version_key(c["version"])
    if c.get("mode") not in {"managed","installer","checkout","native"}:
        raise ValueError("invalid mode")
    if c.get("tag_prefix","skill-v") not in {"skill-v","v"}:
        raise ValueError("invalid tag prefix")
    return c


def cache_root(c):
    return Path(os.environ.get("GALE_SKILL_UPDATE_HOME", str(Path.home()/".cache"/"gale0418-skill-updater"))) / c["repository"].replace("/","--") / c["skill"]


def cache_read(path):
    try:
        v=read_json(path)
        return v if isinstance(v,dict) else {}
    except (OSError,ValueError):
        return {}


def offline():
    return bool(os.environ.get("GALE_SKILL_OFFLINE") or os.environ.get("GALE_SKILL_NO_UPDATE_CHECK"))


def api(c, endpoint, authenticated=False):
    if offline():
        raise RuntimeError("offline mode")
    if c.get("private") and not authenticated:
        raise RuntimeError("private repository: explicit --authenticated required")
    if authenticated:
        result=subprocess.run(["gh","api","--method","GET",endpoint],capture_output=True,timeout=15,check=True)
        return json.loads(result.stdout)
    url="https://api.github.com/"+endpoint.lstrip("/")
    req=Request(url,headers={"Accept":"application/vnd.github+json","User-Agent":"Gale0418-skill-updater/1"})
    with urlopen(req,timeout=2) as res:
        data=res.read(4*1024*1024+1)
    if len(data)>4*1024*1024:
        raise ValueError("release metadata exceeds size limit")
    return json.loads(data)


def asset_name(c, version):
    if c["mode"]=="native":
        return f'{c["skill"]}-{version}-frozen-package.tar.gz'
    return f'skill-{c["skill"]}.zip'


def choose(c,releases,channel):
    allowed={"stable":{2},"beta":{1,2},"dev":{0,1,2}}[channel]
    prefix=c.get("tag_prefix","skill-v")
    candidates=[]
    if not isinstance(releases,list):
        raise ValueError("invalid release listing")
    for r in releases:
        if not isinstance(r,dict) or r.get("draft") or not isinstance(r.get("tag_name"),str):
            continue
        tag=r["tag_name"]
        if not tag.startswith(prefix):
            continue
        v=tag[len(prefix):]
        try:
            key=version_key(v)
        except ValueError:
            continue
        if key[3] not in allowed or bool(r.get("prerelease"))!=(key[3]!=2):
            continue
        name=asset_name(c,v)
        a=next((a for a in r.get("assets",[]) if a.get("name")==name),None)
        if not a or not DIGEST_RE.fullmatch(a.get("digest") or "") or type(a.get("size")) is not int or not 0<a["size"]<=MAX_BYTES:
            continue
        # Never trust remote command strings or arbitrary download URLs.
        expected=f'https://github.com/{c["repository"]}/releases/download/{tag}/{name}'
        if a.get("browser_download_url")!=expected:
            continue
        candidates.append((key,{"version":v,"tag":tag,"asset":name,"url":expected,
                                "sha256":a["digest"][7:],"size":a["size"],
                                "notes":f'https://github.com/{c["repository"]}/releases/tag/{tag}'}))
    return max(candidates,key=lambda x:x[0])[1] if candidates else None


def get_channel(c,explicit):
    if explicit:
        return explicit
    v=cache_read(cache_root(c)/"settings.json").get("channel","stable")
    return v if v in {"stable","beta","dev"} else "stable"


def latest(c,channel,authenticated=False):
    # Check only release metadata, no project data; one bounded request.
    return choose(c,api(c,f'repos/{c["repository"]}/releases?per_page=100',authenticated),channel)


def check(c,args):
    if offline() or (args.automatic and not c.get("auto_check",True)):
        return {"status":"SKIPPED","reason":"offline or explicit opt-in required"}
    if c.get("private") and not args.authenticated:
        return {"status":"SKIPPED","reason":"private repository requires explicit authenticated opt-in"}
    channel=get_channel(c,args.channel)
    path=cache_root(c)/f"check-{channel}.json"
    cache=cache_read(path)
    now=time.time()
    if args.force or now-float(cache.get("checked_at",0))>=DAY or now<float(cache.get("checked_at",0)):
        try:
            release=latest(c,channel,args.authenticated)
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError,URLError) as e:
            cache["checked_at"]=now
            cache["error"]=type(e).__name__
            write_json(path,cache)
            return {"status":"UNAVAILABLE","reason":type(e).__name__}
        cache.update(checked_at=now,release=release,error=None)
        write_json(path,cache)
    if cache.get("error"):
        return {"status":"UNAVAILABLE","reason":cache["error"]}
    r=cache.get("release")
    if not r:
        return {"status":"NO_RELEASE","channel":channel,"installed":c["version"]}
    if version_key(r["version"])<=version_key(c["version"]):
        return {"status":"CURRENT","installed":c["version"],"latest":r["version"],"channel":channel}
    if args.automatic and cache.get("notified_version")==r["version"] and 0<=now-float(cache.get("notified_at",0))<WEEK:
        return {"status":"SUPPRESSED","latest":r["version"]}
    cache.update(notified_version=r["version"],notified_at=now)
    write_json(path,cache)
    return {"status":"UPDATE_AVAILABLE","installed":c["version"],"latest":r["version"],"channel":channel,"release":r["notes"]}


def hash_file(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()


def safe_name(name):
    p=PurePosixPath(name)
    parts=name.split("/")
    if not name or p.is_absolute() or "\\" in name or any(x in {"",".",".."} or x.endswith((" ",".")) or re.search(r'[\x00-\x1f<>:"|?*]',x) for x in parts):
        raise ValueError("unsafe bundle path: "+repr(name))
    if any(re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?",x) for x in parts):
        raise ValueError("reserved Windows path")
    if any(x.lower()==".git" for x in parts) or name==MARKER:
        raise ValueError("forbidden bundle path")
    return name


def linked(path):
    try:
        s=path.lstat()
        return stat.S_ISLNK(s.st_mode) or bool(getattr(s,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400))
    except FileNotFoundError:
        return False


def inventory(root,ignore_marker=False):
    result={}
    for current,dirs,files in os.walk(root,followlinks=False):
        for name in dirs+files:
            path=Path(current)/name
            if linked(path):
                raise ValueError("linked content not managed: "+str(path))
        for name in files:
            path=Path(current)/name
            rel=path.relative_to(root).as_posix()
            if ignore_marker and rel==MARKER:
                continue
            if not path.is_file():
                raise ValueError("non-regular managed file")
            safe_name(rel)
            # Ignore only interpreter caches for an existing source file.
            if path.parent.name=="__pycache__":
                cache=re.fullmatch(r"(.+)\.[a-zA-Z0-9_-]+-\d+(?:\.opt-\w+)?\.pyc",name)
                if cache and (path.parent.parent/(cache[1]+".py")).is_file():
                    continue
            result[rel]=hash_file(path)
    return result


def verify_install(root,c):
    marker=read_json(root/MARKER)
    if marker.get("repository")!=c["repository"] or marker.get("skill")!=c["skill"]:
        raise ValueError("unrelated managed installation")
    if marker.get("files")!=inventory(root,ignore_marker=True):
        raise ValueError("local changes or unmanaged files: refusing to overwrite")
    installed=config(root/"skill-update.json")
    if any(installed[k]!=marker[k] for k in ("repository","skill","version")) or installed["mode"]!="managed":
        raise ValueError("managed marker does not match installed manifest")
    return marker


def check_unique_paths(names):
    # 與解壓檢查使用同一個大小寫規則，也保留安裝收據的路徑。
    seen = {MARKER.casefold()}
    for name in names:
        key = name.casefold()
        if key in seen:
            raise ValueError("duplicate paths or case-insensitive path collision")
        seen.add(key)


def verify_zip(archive,c,release,dest):
    if archive.stat().st_size!=release["size"] or hash_file(archive)!=release["sha256"]:
        raise ValueError("release asset size or SHA-256 mismatch")
    with zipfile.ZipFile(archive) as z:
        infos=z.infolist()
        if not 1<=len(infos)<=MAX_FILES or sum(i.file_size for i in infos)>MAX_BYTES:
            raise ValueError("bundle limits exceeded")
        names=[]
        for i in infos:
            safe_name(i.filename)
            if i.is_dir() or stat.S_ISLNK(i.external_attr>>16):
                raise ValueError("directory entries or symlinks not permitted")
            names.append(i.filename)
        check_unique_paths(names)
        if BUNDLE not in names:
            raise ValueError("duplicate paths or missing bundle manifest")
        manifest=json.loads(z.read(BUNDLE))
        if (manifest.get("schema")!=1 or manifest.get("repository")!=c["repository"] or
            manifest.get("skill")!=c["skill"] or manifest.get("version")!=release["version"]):
            raise ValueError("wrong bundle identity/version")
        expected=manifest.get("files")
        if not isinstance(expected,dict) or set(expected)!=set(names)-{BUNDLE}:
            raise ValueError("bundle inventory mismatch")
        dest.mkdir(parents=True,exist_ok=False)
        for name in names:
            data=z.read(name)
            if name!=BUNDLE and hashlib.sha256(data).hexdigest()!=expected[name]:
                raise ValueError("file hash mismatch: "+name)
            if name==BUNDLE:
                continue
            out=dest.joinpath(*name.split("/"))
            out.parent.mkdir(parents=True,exist_ok=True)
            out.write_bytes(data)
            if os.name!="nt":
                out.chmod(0o755 if (z.getinfo(name).external_attr>>16)&0o111 else 0o644)
    installed=config(dest/"skill-update.json")
    if any(installed[k]!=manifest[k] for k in ("repository","skill","version")) or installed["mode"]!=c["mode"]:
        raise ValueError("inconsistent installed manifest")
    if not (dest/"SKILL.md").is_file() or not (dest/"scripts"/"skill_update.py").is_file():
        raise ValueError("missing skill entry/updater")
    return manifest


def download(c,r,authenticated,folder):
    folder.mkdir(parents=True,exist_ok=False)
    target=folder/r["asset"]
    if authenticated:
        subprocess.run(["gh","release","download",r["tag"],"--repo",c["repository"],"--pattern",r["asset"],"--dir",str(folder)],check=True,timeout=300)
    else:
        req=Request(r["url"],headers={"User-Agent":"Gale0418-skill-updater/1"})
        with urlopen(req,timeout=30) as src,target.open("xb") as dst:
            count=0
            while True:
                data=src.read(1024*1024)
                if not data:break
                count+=len(data)
                if count>r["size"] or count>MAX_BYTES:
                    raise ValueError("download size exceeded")
                dst.write(data)
    if target.stat().st_size!=r["size"] or hash_file(target)!=r["sha256"]:
        raise ValueError("release asset SHA-256/size mismatch")
    return target


def safe_destination(dest,c):
    p=Path(os.path.abspath(dest.expanduser()))
    if p.name!=c["skill"] or p.parent.name!="skills" or p.parent.parent.name not in {".codex",".agents",".claude"}:
        raise ValueError("destination must be a named skill inside .codex/skills, .agents/skills or .claude/skills")
    for path in [p,p.parent,p.parent.parent]:
        if linked(path):
            raise ValueError("junction/symlink installation: use native/source workflow")
    if p.exists() and (not p.is_dir() or (p/".git").exists()):
        raise ValueError("not an isolated skill directory")
    return p


def backup_parent(dest):
    p=dest.parent.parent/".skill-ota-backups"/dest.name
    for part in (p,p.parent):
        if linked(part):
            raise ValueError("linked backup directory")
    p.mkdir(parents=True,exist_ok=True)
    return p


@contextmanager
def transaction_lock(parent):
    lock=parent/".transaction-lock"
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError("another update or interrupted transaction exists; inspect backups before recovery")
    try:
        yield
    finally:
        lock.rmdir()


def swap_tree(dest,stage,backup):
    # Renames occur on the same filesystem; failure restores the old directory.
    moved=False
    try:
        if dest.exists():
            os.replace(dest,backup)
            moved=True
        os.replace(stage,dest)
    except BaseException:
        if moved and not dest.exists():
            os.replace(backup,dest)
        raise


def current_release(installed,latest,allow_current):
    if installed is None:
        return None
    if version_key(latest)<version_key(installed) or (latest==installed and not allow_current):
        return {"status":"CURRENT","latest":latest,"installed":installed}
    return None


def apply_managed(c,source,dest,yes,allow_current=False):
    if c["mode"]!="managed" or not yes:
        raise ValueError("only isolated managed copies may be applied, with --yes")
    dest=safe_destination(dest,c)
    dest.parent.mkdir(parents=True,exist_ok=True)
    parent=backup_parent(dest)
    with transaction_lock(parent):
        # Recheck under the transaction lock in case another update won the race.
        installed=verify_install(dest,c)["version"] if dest.exists() else None
        new=config(source/"skill-update.json")
        if (new["repository"],new["skill"],new["mode"])!=(c["repository"],c["skill"],"managed"):
            raise ValueError("unrelated staging tree")
        current=current_release(installed,new["version"],allow_current)
        if current:
            return current
        with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".ota-stage-") as temp:
            stage=Path(temp)/"payload"
            shutil.copytree(source,stage)
            marker={"repository":c["repository"],"skill":c["skill"],"version":new["version"],"files":inventory(stage)}
            write_json(stage/MARKER,marker)
            backup=parent/f"backup-{time.time_ns()}"
            swap_tree(dest,stage,backup)
    return {"status":"APPLIED","version":new["version"],"destination":str(dest),"backup":str(backup) if backup.exists() else None,"restart_required":True}


def rollback(c,dest,yes):
    if c["mode"]!="managed" or not yes:
        raise ValueError("managed copies only; native/checkout uses its own rollback")
    dest=safe_destination(dest,c)
    parent=backup_parent(dest)
    with transaction_lock(parent):
        current=verify_install(dest,c)
        options=sorted((p for p in parent.glob("backup-*") if p.is_dir() and not linked(p)),reverse=True)
        if not options:
            raise ValueError("no managed backup available")
        old=options[0]
        previous=verify_install(old,c)
        new_backup=parent/f"backup-{time.time_ns()}"
        swap_tree(dest,old,new_backup)
    return {"status":"ROLLED_BACK","from":current["version"],"to":previous["version"],"restart_required":True,"backup":str(new_backup)}


def update(c,args):
    if not args.yes:
        raise ValueError("explicit --yes required; never update during skill activation")
    channel=get_channel(c,args.channel)
    r=latest(c,channel,args.authenticated)
    if not r:
        raise ValueError("no compatible verified release asset")
    installed=c["version"]
    if args.apply:
        if c["mode"]!="managed" or args.dest is None:
            raise ValueError("--apply requires a managed skill and explicit --dest")
        dest=safe_destination(args.dest,c)
        installed=verify_install(dest,c)["version"] if dest.exists() else None
    current=current_release(installed,r["version"],args.allow_current)
    if current:
        return current
    base=cache_root(c)/"staged"
    base.mkdir(parents=True,exist_ok=True)
    folder=Path(tempfile.mkdtemp(dir=base,prefix=r["version"]+"-"))
    try:
        asset=download(c,r,args.authenticated,folder/"download")
        if c["mode"]=="native":
            return {"status":"VERIFIED_NATIVE_PACKAGE","version":r["version"],"package":str(asset),"next":"Use the existing receipt-bound native install and rollback; no runtime changed."}
        stage=folder/"payload"
        verify_zip(asset,c,r,stage)
        if args.apply:
            return apply_managed(c,stage,dest,args.yes,args.allow_current)
        return {"status":"VERIFIED_STAGED","version":r["version"],"directory":str(stage),"archive":str(asset),"mode":c["mode"],"next":"Follow local maintenance instructions in a later session; no active installation changed."}
    except BaseException:
        shutil.rmtree(folder,ignore_errors=True)
        raise


def package(c,args):
    if c["mode"]=="native":
        raise ValueError("native releases must use the existing native release pipeline")
    repo=args.repo_root.resolve()
    source=repo/c.get("package_root",".")
    if source.resolve()!=ROOT:
        raise ValueError("package root must match updater's own source root")
    paths=c.get("package_paths",[])
    if not paths or not all(isinstance(x,str) and safe_name(x) for x in paths):
        raise ValueError("explicit package allowlist required")
    prefix=source.relative_to(repo).as_posix()
    prefixes=[str(PurePosixPath(prefix)/p) if prefix!="." else p for p in paths]
    raw=subprocess.check_output(["git","-C",str(repo),"ls-files","-z","--",*prefixes])
    names=[x.decode("utf-8") for x in raw.split(b"\0") if x]
    chosen={}
    total=0
    for name in names:
        path=repo.joinpath(*name.split("/"))
        rel=path.relative_to(source).as_posix()
        safe_name(rel)
        if rel in {BUNDLE,MARKER} or linked(path) or not path.is_file() or any(linked(a) for a in path.parents if a!=repo and repo in a.parents):
            raise ValueError("unsafe package source "+rel)
        size=path.stat().st_size
        total+=size
        if total>MAX_BYTES or len(chosen)>=MAX_FILES-1:
            raise ValueError("package exceeds size/file limit")
        if rel in chosen:  # multiple Git index stages for the same path
            raise ValueError("duplicate paths in package sources")
        chosen[rel]=path
    check_unique_paths([BUNDLE, *chosen])
    required={"SKILL.md","skill-update.json","scripts/skill_update.py"}
    if not required<=set(chosen):
        raise ValueError("missing package files: "+str(required-set(chosen)))
    for name,path in chosen.items():
        if path.name=="SKILL.md":
            header=path.read_text(encoding="utf-8").split("---",2)
            if len(header)<3 or not re.search(r"(?m)^  version: [\"']?"+re.escape(c["version"])+r"[\"']?\s*$",header[1]):
                raise ValueError("SKILL.md version differs from release manifest: "+name)
    manifest={"schema":1,"repository":c["repository"],"skill":c["skill"],"version":c["version"],
              "commit":subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"],text=True).strip(),
              "files":{name:hash_file(path) for name,path in chosen.items()}}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(args.out,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name,path in sorted(chosen.items()):
            z.write(path,name)
        z.writestr(BUNDLE,json.dumps(manifest,ensure_ascii=False,sort_keys=True))
    if args.out.stat().st_size>MAX_BYTES:
        raise ValueError("compressed package too large")
    return {"status":"PACKAGED","version":c["version"],"files":len(chosen),"sha256":hash_file(args.out),"asset":str(args.out)}


def doctor(c,args):
    root=args.dest.resolve() if args.dest else ROOT
    checks={}
    try:
        local=config(root/"skill-update.json")
        checks["manifest"]=(local["skill"],local["repository"])==(c["skill"],c["repository"])
        skill=(root/"SKILL.md").read_text(encoding="utf-8")
        checks["metadata_version"]=bool(re.search(r"(?m)^  version: [\"']?"+re.escape(local["version"])+r"[\"']?\s*$",skill.split("---",2)[1]))
    except (OSError,ValueError,KeyError,IndexError):
        checks["manifest"]=False
    checks["updater"]= (root/"scripts"/"skill_update.py").is_file()
    if (root/MARKER).exists():
        try:
            verify_install(root,c)
            checks["managed_integrity"]=True
        except (OSError,ValueError):
            checks["managed_integrity"]=False
    return {"status":"PASS" if all(checks.values()) else "FAIL","checks":checks,"mode":c["mode"],"python":sys.version.split()[0],"gh_available":bool(shutil.which("gh")),"network_used":False}


def upstream(c,args):
    u=c.get("upstream")
    if not u:
        return {"status":"NOT_CONFIGURED"}
    if not REPO_RE.fullmatch(u.get("repository","")) or not re.fullmatch(r"[0-9a-f]{40}",u.get("commit","")) or not re.fullmatch(r"[A-Za-z0-9._/-]+",u.get("branch","")):
        raise ValueError("invalid upstream configuration")
    data=api({"repository":u["repository"],"private":False},
             f'repos/{u["repository"]}/compare/{u["commit"]}...{quote(u["branch"],safe="")}',args.authenticated)
    return {"status":"UPSTREAM_COMPARISON","pinned":u["commit"],"ahead_by":data.get("ahead_by"),"behind_by":data.get("behind_by"),"comparison":f'https://github.com/{u["repository"]}/compare/{u["commit"]}...{u["branch"]}',"note":"Read-only; review upstream license and compatibility before any port."}


def self_test():
    import unittest
    class Tests(unittest.TestCase):
        def setUp(self):
            self.c={"schema":1,"repository":"Gale0418/test","skill":"test","version":"1.0.0","mode":"managed"}
        def release(self,v,pre):
            tag="skill-v"+v
            name="skill-test.zip"
            return {"tag_name":tag,"draft":False,"prerelease":pre,"assets":[{"name":name,"digest":"sha256:"+"1"*64,"size":1,"browser_download_url":f"https://github.com/Gale0418/test/releases/download/{tag}/{name}"}]}
        def test_channels(self):
            a=[self.release("1.1.0",False),self.release("1.2.0-beta.1",True),self.release("2.0.0-dev.1",True)]
            self.assertEqual(choose(self.c,a,"stable")["version"],"1.1.0")
            self.assertEqual(choose(self.c,a,"beta")["version"],"1.2.0-beta.1")
            self.assertEqual(choose(self.c,a,"dev")["version"],"2.0.0-dev.1")
            self.assertGreater(version_key("1.0.0"),version_key("1.0.0-beta.9"))
        def test_channel_choice_is_order_independent(self):
            from itertools import permutations
            releases = [self.release("1.10.0",False), self.release("1.9.0",False),
                        self.release("2.0.0-beta.1",True), self.release("2.1.0-dev.1",True)]
            for order in permutations(releases):
                for channel, expected in (("stable","1.10.0"), ("beta","2.0.0-beta.1"), ("dev","2.1.0-dev.1")):
                    self.assertEqual(choose(self.c,list(order),channel)["version"],expected)
        def test_release_identity(self):
            r=self.release("1.1.0",False)
            r["assets"][0]["digest"]=None
            self.assertIsNone(choose(self.c,[r],"stable"))
            r=self.release("1.1.0",False)
            r["assets"][0]["browser_download_url"]="https://evil.invalid/file"
            self.assertIsNone(choose(self.c,[r],"stable"))
        def test_paths(self):
            for name in ("../x","/x","x\\y","a/../b","a/.git/x","CON","a:stream","a//b","a."):
                with self.subTest(name=name),self.assertRaises(ValueError):
                    safe_name(name)
        def test_package_rejects_duplicate_index_entries(self):
            from unittest.mock import patch
            with tempfile.TemporaryDirectory() as td:
                root = Path(td).resolve()
                (root/"item").write_bytes(b"ok")
                args = argparse.Namespace(repo_root=root, out=root/"asset.zip")
                cfg = dict(self.c, package_paths=["item"])
                with patch(__name__+".ROOT",root), patch.object(subprocess,"check_output",return_value=b"item\0item\0"):
                    with self.assertRaisesRegex(ValueError,"duplicate paths"):
                        package(cfg,args)
                self.assertFalse(args.out.exists())
        def test_path_casefolding_and_reserved_names(self):
            import itertools
            values = ["a", "A", "ss", "ß", "目錄/a", "目錄/A", MARKER.upper()]
            for pair in itertools.product(values, repeat=2):
                if len({x.casefold() for x in (*pair, MARKER)}) == 3:
                    check_unique_paths(pair)
                else:
                    with self.assertRaises(ValueError):
                        check_unique_paths(pair)
        def payload(self,root,v):
            root.mkdir()
            write_json(root/"skill-update.json",dict(self.c,version=v))
            (root/"SKILL.md").write_text(v,encoding="utf-8")
            (root/"scripts").mkdir()
            (root/"scripts"/"skill_update.py").write_text("demo",encoding="utf-8")
        def test_apply_rollback_and_modified_refusal(self):
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)
                dest=p/".codex"/"skills"/"test"
                self.payload(p/"one","1.0.0")
                self.payload(p/"two","1.1.0")
                apply_managed(self.c,p/"one",dest,True)
                apply_managed(self.c,p/"two",dest,True)
                self.assertEqual((dest/"SKILL.md").read_text(),"1.1.0")
                rollback(self.c,dest,True)
                self.assertEqual((dest/"SKILL.md").read_text(),"1.0.0")
                (dest/"user.txt").write_text("do not delete")
                with self.assertRaises(ValueError):
                    apply_managed(self.c,p/"two",dest,True)
                self.assertTrue((dest/"user.txt").is_file())
        def test_target_version_and_race(self):
            from unittest.mock import patch
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)
                dest=p/".codex"/"skills"/"test"
                self.payload(p/"new","3.0.0")
                self.payload(p/"mid","2.0.0")
                args=argparse.Namespace(yes=True,apply=True,dest=dest,channel="stable",
                                        authenticated=False,allow_current=False)
                apply_managed(self.c,p/"new",dest,True)
                with patch(__name__+".latest",return_value={"version":"2.0.0"}):
                    self.assertEqual(update(self.c,args)["installed"],"3.0.0")
                self.assertEqual(apply_managed(self.c,p/"mid",dest,True,True)["status"],"CURRENT")
                self.assertEqual(verify_install(dest,self.c)["version"],"3.0.0")
                with patch(__name__+".latest",return_value={"version":"4.0.0"}), \
                     patch(__name__+".cache_root",return_value=p), \
                     patch(__name__+".download",side_effect=RuntimeError("download reached")):
                    with self.assertRaisesRegex(RuntimeError,"download reached"):
                        update(dict(self.c,version="4.0.0"),args)

        def test_python_cache_and_unknown_files(self):
            import py_compile
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)
                dest=p/".codex"/"skills"/"test"
                self.payload(p/"one","1.0.0")
                self.payload(p/"two","2.0.0")
                apply_managed(self.c,p/"one",dest,True)
                cache=Path(py_compile.compile(str(dest/"scripts"/"skill_update.py"),doraise=True))
                apply_managed(self.c,p/"two",dest,True)
                rollback(self.c,dest,True)
                verify_install(dest,self.c)
                for name in ("notes.txt","unknown.cpython-311.pyc"):
                    extra=cache.with_name(name)
                    extra.write_bytes(b"keep")
                    with self.assertRaises(ValueError):
                        verify_install(dest,self.c)
                    extra.unlink()

        def test_unmanaged_refusal(self):
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)
                dest=p/".agents"/"skills"/"test"
                dest.mkdir(parents=True)
                (dest/"user.txt").write_text("keep")
                self.payload(p/"one","1.1.0")
                with self.assertRaises((ValueError,OSError)):
                    apply_managed(self.c,p/"one",dest,True)
                self.assertEqual((dest/"user.txt").read_text(),"keep")
        def test_verified_zip_and_tamper(self):
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)
                self.payload(p/"one","1.1.0")
                archive=p/"asset.zip"
                files=inventory(p/"one")
                with zipfile.ZipFile(archive,"w") as z:
                    for name in files:z.write(p/"one"/name,name)
                    z.writestr(BUNDLE,json.dumps(dict(self.c,version="1.1.0",files=files)))
                r={"size":archive.stat().st_size,"sha256":hash_file(archive),"version":"1.1.0"}
                verify_zip(archive,self.c,r,p/"out")
                self.assertEqual((p/"out"/"SKILL.md").read_text(),"1.1.0")
                r["sha256"]="0"*64
                with self.assertRaises(ValueError):verify_zip(archive,self.c,r,p/"bad")
                self.assertFalse((p/"bad").exists())
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


def native_identity(root):
    if root is None:
        raise ValueError("explicit --native-root is required: installed Mission Center plugin root or source checkout, not target workspace")
    root=root.expanduser().resolve()
    release=read_json(root/".codex-plugin"/"release.json")
    plugin=read_json(root/".codex-plugin"/"plugin.json")
    if release.get("kind")!="mission-center-release" or release.get("pluginName")!="mission-center" or plugin.get("name")!="mission-center":
        raise ValueError("not a Mission Center native release root")
    if release.get("version")!=plugin.get("version") or release.get("runtime")!="rust" or release.get("rustOnly") is not True or release.get("installable") is not True:
        raise ValueError("inconsistent native release identity")
    if release.get("verification",{}).get("packageFormat")!="frozen-package-v1" or release.get("verification",{}).get("checksum")!="sha256":
        raise ValueError("unverified native release contract")
    version_key(release["version"])
    return release["version"],root


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native-root",type=Path,help="explicit verified native plugin or source root")
    subs=p.add_subparsers(dest="action",required=True)
    for name in ("check","update","upstream-check"):
        s=subs.add_parser(name)
        s.add_argument("--authenticated",action="store_true",help="use locally authenticated gh CLI; never read credentials")
        if name in ("check","update"):
            s.add_argument("--channel",choices=("stable","beta","dev"))
        if name=="check":
            s.add_argument("--automatic",action="store_true")
            s.add_argument("--force",action="store_true")
        if name=="update":
            s.add_argument("--yes",action="store_true")
            s.add_argument("--apply",action="store_true")
            s.add_argument("--dest",type=Path)
            s.add_argument("--allow-current",action="store_true",help="allow staging or reinstalling the same version, never downgrade")
    s=subs.add_parser("channel")
    s.add_argument("channel",choices=("stable","beta","dev"))
    s=subs.add_parser("rollback")
    s.add_argument("--dest",type=Path,required=True)
    s.add_argument("--yes",action="store_true")
    s=subs.add_parser("doctor")
    s.add_argument("--dest",type=Path)
    s=subs.add_parser("package")
    s.add_argument("--repo-root",type=Path,required=True)
    s.add_argument("--out",type=Path,required=True)
    subs.add_parser("self-test")
    a=p.parse_args()
    if a.action=="self-test":
        return self_test()
    try:
        c=config()
        if a.action in {"check","update","doctor"}:
            if a.action=="check" and a.automatic and os.environ.get("GALE_MISSION_CENTER_OTA")!="1":
                print(json.dumps({"status":"SKIPPED","reason":"native offline default"}))
                return 0
            c["version"],native_root=native_identity(a.native_root)
        if a.action=="doctor":
            r={"status":"PASS","checks":{"native_release_identity":True,"companion_manifest":True},"installed":c["version"],"network_used":False,"scope":"metadata only; use native selector and mission-center doctor for runtime/workspace verification"}
        elif a.action=="check":r=check(c,a)
        elif a.action=="update":r=update(c,a)
        elif a.action=="rollback":r=rollback(c,a.dest,a.yes)
        elif a.action=="upstream-check":r=upstream(c,a)
        elif a.action=="package":r=package(c,a)
        else:
            write_json(cache_root(c)/"settings.json",{"channel":a.channel})
            r={"status":"CHANNEL_SET","channel":a.channel}
        print(json.dumps(r,ensure_ascii=True))
        return 1 if r.get("status")=="FAIL" else 0
    except (OSError,ValueError,KeyError,RuntimeError,subprocess.SubprocessError,zipfile.BadZipFile) as e:
        # Do not echo credential-bearing process output or untrusted server text.
        msg=str(e) if isinstance(e,(ValueError,RuntimeError)) else type(e).__name__
        print(json.dumps({"status":"BLOCKED","reason":msg},ensure_ascii=True))
        return 1


if __name__=="__main__":
    raise SystemExit(main())
