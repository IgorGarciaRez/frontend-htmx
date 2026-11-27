"""Prepara e inicia o backend e o front-end.

Uso: python iniciar.py [--resetar]
O backend deve estar na pasta projeto-gestao-tccs-main, no mesmo nível desta pasta.
"""
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

FRONT = Path(__file__).resolve().parent
BACK = FRONT.parent / "projeto-gestao-tccs-main"
WIN = sys.platform == "win32"


def python_venv(pasta, nome):
    exe = pasta / nome / ("Scripts/python.exe" if WIN else "bin/python")
    if not exe.exists():
        subprocess.run([sys.executable, "-m", "venv", str(pasta / nome)], check=True)
        subprocess.run([str(exe), "-m", "pip", "install", "-r", str(pasta / "requirements.txt")], check=True)
    return str(exe)


def executar(comando, pasta):
    subprocess.Popen(comando, cwd=pasta, creationflags=subprocess.CREATE_NEW_CONSOLE if WIN else 0)


py_back = python_venv(BACK, "venv")
banco_novo = not (BACK / "db.sqlite3").exists()
subprocess.run([py_back, "manage.py", "migrate"], cwd=BACK, check=True)
if banco_novo or "--resetar" in sys.argv:
    subprocess.run([py_back, "load.py"], cwd=BACK, check=True)

executar([py_back, "manage.py", "runserver", "127.0.0.1:8000"], BACK)
executar([python_venv(FRONT, ".venv"), "app.py"], FRONT)

for _ in range(60):  # Aguarda o front-end por até 30 s.
    try:
        socket.create_connection(("127.0.0.1", 5000), timeout=1).close()
        break
    except OSError:
        time.sleep(0.5)
webbrowser.open("http://127.0.0.1:5000/")
