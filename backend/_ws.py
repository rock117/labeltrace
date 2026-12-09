from pathlib import Path
p = Path(r"C:\rock\coding\code\my\MyApp\labeltrace\frontend\src\lib\workspaceStorage.ts")
t = p.read_text(encoding="utf-8")
# find setWorkspaceProject
idx = t.find("export function setWorkspaceProject")
print(t[idx:idx+1200])
print("====")
idx2 = t.find("export function writeWorkspaceProject")
if idx2<0: idx2 = t.find("function writeWorkspace")
print(t[idx2:idx2+800] if idx2>=0 else "no write")
