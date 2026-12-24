import hashlib,json,shutil,subprocess,sys
from pathlib import Path
root=Path(sys.argv[1]); out=Path(sys.argv[2]); out.mkdir(parents=True)
meta=json.loads((root/'qa/core_to_full/core_118_hashes.json').read_text()); external=['document_page','document_knowledge']; old=[m for m in meta['modules'] if m not in external]
archive=subprocess.Popen(['git','archive',meta['core_commit'],*old],cwd=root,stdout=subprocess.PIPE)
subprocess.run(['tar','-x','-C',str(out)],stdin=archive.stdout,check=True);archive.stdout.close();assert archive.wait()==0
for name in external:shutil.copytree(root/name,out/name)
actual={str(f.relative_to(out)):hashlib.sha256(f.read_bytes()).hexdigest() for f in out.rglob('*') if f.is_file()};assert actual==meta['files'],f'Mismatches: {sorted(k for k in actual.keys()|meta["files"].keys() if actual.get(k)!=meta["files"].get(k))}'
print(f'EXACT CORE ADDON PAYLOAD VERIFIED: {len(meta["modules"])} modules, {len(actual)} files; archive SHA256 {meta["archive_sha256"]}')
