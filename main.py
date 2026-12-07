import os, shutil

src = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'keyframes.jpg')
if not os.path.isfile(src):
    raise SystemExit('keyframes.jpg missing next to main.py')
if os.path.getsize(src) == 0:
    raise SystemExit('keyframes.jpg is empty')
out = os.path.join(os.environ.get('MAKEFUN_OUTPUT_DIR', '/output'), 'entry.png')
shutil.copyfile(src, out)
os.chmod(out, 0o644)
if os.path.getsize(out) != os.path.getsize(src):
    raise SystemExit('copied entry.png size does not match keyframes.jpg')
print(out)
