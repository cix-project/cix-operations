#!/usr/bin/env python3
"""Stage the integrated runtime closure; execute only from the root scheduler."""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
DATA_ROOT=Path(os.environ.get('CIX_DATA_ROOT', '/home/user/data/cix'))
BUILD_ROOT=DATA_ROOT/'builds/2212daa2f4fc44d123194dcef1e8734132bf8345'
ARTIFACT=Path(os.environ.get('CIX_NATIVE_BIN_DIR', str(BUILD_ROOT/'native/bin')))
PYTHON_ENV=Path(os.environ.get('CIX_PYTHON_ENV', str(DATA_ROOT/'envs/python312/2212daa2f4fc44d123194dcef1e8734132bf8345')))
NATIVE_LIBRARY = 'libcix_native.so'
PAQ_NAMES=('v215','v216','joint-discount','store-state')
PACKAGE_VERSIONS={'numpy':'2.5.3','imagecodecs':'2026.8.16','Brotli':'1.2.0'}

def digest(path:Path)->str:return hashlib.sha256(path.read_bytes()).hexdigest()
def copy_file(source:Path,dest:Path):
 if not source.is_file():raise SystemExit(f'missing staging dependency: {source}')
 dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest)
def ignore_generated(directory,names):
 return {name for name in names if name == '__pycache__' or name.endswith('.pyc')}
def elf_dependencies(path: Path) -> dict:
 output=subprocess.run(['ldd',str(path)],text=True,capture_output=True,check=False).stdout
 libraries=[]
 for line in output.splitlines():
  candidate=line.split('=>',1)[-1].strip().split(' ',1)[0]
  library=Path(candidate)
  if library.is_absolute() and library.is_file(): libraries.append({'path':str(library),'sha256':digest(library)})
 return {'ldd_output':output,'resolved_libraries':libraries}
def verified_runtime_manifest(environment: Path, manifest: Path, expected_sha256: str) -> dict:
 """Explicit standalone adapter: no discovery, host fallback, or unpinned paths."""
 if not expected_sha256 or digest(manifest) != expected_sha256:
  raise SystemExit('selected runtime manifest digest mismatch')
 data=json.loads(manifest.read_text())
 if data.get('schema') != 'cix-stable-python-runtime-binding-v1' or data.get('status') != 'READY_TO_BIND_QUALIFIED_HOST_WITH_EXPLICIT_ENVIRONMENT':
  raise SystemExit('unsupported selected runtime manifest')
 if Path(data['root']).resolve() != environment or Path(data['interpreter']).resolve() != (environment/'bin/python3').resolve():
  raise SystemExit('selected runtime manifest root/interpreter mismatch')
 if data['package_versions'] != PACKAGE_VERSIONS:
  raise SystemExit('selected runtime manifest package versions mismatch')
 files=data['files']
 if files.get('bin/python3',{}).get('sha256') != data['interpreter_sha256']:
  raise SystemExit('selected runtime manifest interpreter hash mismatch')
 for relative,row in files.items():
  part=Path(relative); path=environment/part
  if part.is_absolute() or '..' in part.parts or not path.resolve(strict=True).is_relative_to(environment):
   raise SystemExit(f'selected runtime manifest path escapes environment: {relative}')
  if not path.is_file() or path.stat().st_size != row['bytes'] or digest(path) != row['sha256']:
   raise SystemExit(f'selected runtime manifest file hash mismatch: {relative}')
 site=environment/'lib/python3.12/site-packages'
 for path in site.rglob('*'):
  if not path.resolve(strict=True).is_relative_to(environment):
   raise SystemExit(f'selected runtime package path escapes environment: {path}')
  if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
   if str(path.relative_to(environment)) not in files:
    raise SystemExit(f'selected runtime package file is not pinned: {path}')
 if digest(manifest) != expected_sha256:raise SystemExit('selected runtime manifest changed during verification')
 return data
def selected_python_identity(environment: Path, runtime_manifest: Path | None = None, manifest_sha256: str | None = None) -> dict:
 """Probe the interpreter being copied, with staging-process imports isolated."""
 environment=environment.resolve(strict=True)
 interpreter=environment/'bin/python3'
 if not interpreter.is_file():raise SystemExit(f'missing selected Python interpreter: {interpreter}')
 if (runtime_manifest is None) != (manifest_sha256 is None):
  raise SystemExit('standalone layout requires both runtime manifest and SHA256')
 manifest=verified_runtime_manifest(environment,runtime_manifest,manifest_sha256) if runtime_manifest else None
 interpreter_hash=digest(interpreter)
 probe='''import importlib.metadata, json, sys, sysconfig
packages={}
for name in ("numpy", "imagecodecs", "Brotli"):
 try:
  distribution=importlib.metadata.distribution(name)
  packages[name]={"version":distribution.version,"location":str(distribution.locate_file(""))}
 except importlib.metadata.PackageNotFoundError:
  packages[name]={"version":None,"location":None}
print(json.dumps({"python":{"executable":sys.executable,"version":sys.version,
 "version_info":list(sys.version_info[:3]),"prefix":sys.prefix,"base_prefix":sys.base_prefix,
 "stdlib":sysconfig.get_path("stdlib"),"purelib":sysconfig.get_path("purelib"),
 "platlib":sysconfig.get_path("platlib")},"packages":packages}))
'''
 if manifest:
  probe='import sys\nsys.path.insert(0, '+repr(str(environment/'lib/python3.12/site-packages'))+')\n'+probe
 try:
  result=subprocess.run([str(interpreter),'-I','-B','-c',probe],text=True,capture_output=True,check=True)
  observed=json.loads(result.stdout)
 except (OSError,subprocess.CalledProcessError,ValueError) as error:
  raise SystemExit(f'cannot verify selected Python environment: {environment}') from error
 identity=observed['python']; expected_site=environment/'lib/python3.12/site-packages'
 if identity['version_info'][:2] != [3,12]:raise SystemExit('selected Python environment must use Python 3.12')
 if Path(identity['prefix']).resolve() != environment:
  raise SystemExit('selected Python interpreter prefix does not match --python-environment')
 if Path(identity['executable']).resolve() != interpreter.resolve():
  raise SystemExit('selected Python executable identity does not match its interpreter')
 for key in ('purelib','platlib'):
  if manifest:
   if not Path(identity[key]).resolve().is_relative_to(environment):
    raise SystemExit(f'selected Python {key} is outside manifest environment')
  elif Path(identity[key]).resolve() != expected_site.resolve():
   raise SystemExit(f'selected Python {key} does not match copied site-packages')
 if manifest and (Path(identity['base_prefix']).resolve() != environment or Path(identity['stdlib']).resolve() != environment/'lib/python3.12'):
  raise SystemExit('selected standalone Python base/stdlib does not match manifest environment')
 for name,version in PACKAGE_VERSIONS.items():
  package=observed['packages'][name]
  if package['version'] != version:raise SystemExit(f'selected Python package version mismatch: {name}')
  if not package['location'] or Path(package['location']).resolve() != expected_site.resolve():
   raise SystemExit(f'selected Python package is outside copied environment: {name}')
 if digest(interpreter) != interpreter_hash:raise SystemExit('selected Python interpreter changed during identity probe')
 if manifest:
  verified_runtime_manifest(environment,runtime_manifest,manifest_sha256)
  identity.update({'layout':'verified-standalone-manifest','runtime_manifest':str(runtime_manifest),
   'runtime_manifest_sha256':manifest_sha256,'copied_package_site':str(expected_site)})
 identity.update({'environment':str(environment),'requested_executable':str(interpreter),
  'resolved_executable':str(interpreter.resolve()),'executable_sha256':interpreter_hash,
  'identity_scope':'Selected interpreter, prefix, package metadata locations and versions verified; full environment/stdlib/ELF closure is not established by this probe.',
  'host_pinned_limitation':'The staged interpreter and standard library remain host-pinned; this is a qualified-host stage, not a portable Python distribution.'})
 return {'python':identity,'packages':{name:row['version'] for name,row in observed['packages'].items()},
  'package_origins':observed['packages']}
def elf_files(root: Path) -> list[Path]:
 result=[]
 for path in sorted(root.rglob('*')):
  if path.is_file():
   with path.open('rb') as handle:
    if handle.read(4) == b'\x7fELF':result.append(path)
 return result
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--destination',type=Path,required=True);p.add_argument('--native-bin-dir',type=Path,default=ARTIFACT);p.add_argument('--paq-bin-dir',type=Path,default=BUILD_ROOT/'paq/bin');p.add_argument('--python-environment',type=Path,default=PYTHON_ENV);p.add_argument('--python-runtime-manifest',type=Path);p.add_argument('--python-runtime-manifest-sha256');p.add_argument('--execute',action='store_true');a=p.parse_args()
 dst=a.destination.resolve()
 if not a.execute: print(f'plan: stage integrated runtime into {dst}; pass --execute under scheduler');return
 if dst.exists():raise SystemExit(f'refusing to overwrite destination: {dst}')
 python_environment=a.python_environment.resolve(strict=True)
 python_identity=selected_python_identity(python_environment,a.python_runtime_manifest,a.python_runtime_manifest_sha256)
 libexec=dst/'libexec/cix'; bindir=dst/'bin'; pyroot=dst/'python'; site=pyroot/'site-packages'
 native=a.native_bin_dir.resolve()
 for name,target in [('cix','cix-native'),('uncix','uncix-native'),('cixcat','cixcat-native'),(NATIVE_LIBRARY,NATIVE_LIBRARY)]:copy_file(native/name,libexec/target)
 for name in PAQ_NAMES:copy_file(a.paq_bin_dir.resolve()/f'paq8px-{name}',libexec/f'paq8px-{name}')
 shutil.copytree(ROOT/'runtime/cix_runtime',site/'cix_runtime',ignore=ignore_generated)
 venv=python_environment/'lib/python3.12/site-packages'
 for name in ('numpy','numpy.libs','numpy-2.5.3.dist-info','imagecodecs','imagecodecs.libs','imagecodecs-2026.8.16.dist-info','_brotli.cpython-312-x86_64-linux-gnu.so','brotli.py','brotli-1.2.0.dist-info'):
  source=venv/name
  if source.is_dir(): shutil.copytree(source,site/name,ignore=ignore_generated)
  else: copy_file(source,site/name)
 wrapper='#!/bin/sh\nroot="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"\nunset PYTHONHOME\nexport PYTHONPATH="$root/python/site-packages"\nexport LD_LIBRARY_PATH="$root/python/site-packages/imagecodecs.libs"\nexport CIX_RUNTIME_PROGRAM="$(basename -- "$0")"\nexport CIX_BACKEND_ROOT="$root/libexec/cix"\nexec "$root/python/bin/python3" -m cix_runtime.cli "$@"\n'
 bindir.mkdir(parents=True);(bindir/'cix').write_text(wrapper);(bindir/'cix').chmod(0o755)
 for name in ('uncix','cixcat'):(bindir/name).write_text(wrapper);(bindir/name).chmod(0o755)
 (pyroot/'bin').mkdir(parents=True);shutil.copy2(python_environment/'bin/python3',pyroot/'bin/python3')
 if digest(pyroot/'bin/python3') != python_identity['python']['executable_sha256']:
  raise SystemExit('staged Python interpreter does not match selected identity')
 if a.python_runtime_manifest:
  manifest=verified_runtime_manifest(python_environment,a.python_runtime_manifest,a.python_runtime_manifest_sha256)
  for relative,row in manifest['files'].items():
   prefix='lib/python3.12/site-packages/'
   if relative.startswith(prefix) and not relative.startswith(prefix+'cix_runtime/'):
    staged=site/relative.removeprefix(prefix)
    if not staged.is_file() or digest(staged) != row['sha256']:
     raise SystemExit(f'staged Python package does not match selected manifest: {relative}')
 staged_elfs=elf_files(dst)
 receipt={'schema':'cix-integrated-runtime-stage-v1','destination':str(dst),'native_bin_dir':str(native),'files':{str(p.relative_to(dst)):digest(p) for p in sorted(dst.rglob('*')) if p.is_file()},'external_dependencies':{'elfs':{str(path.relative_to(dst)):elf_dependencies(path) for path in staged_elfs},**python_identity}}
 (dst/'runtime-stage.json').write_text(json.dumps(receipt,indent=2)+'\n')
if __name__=='__main__':main()
